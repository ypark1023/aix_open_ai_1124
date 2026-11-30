import asyncio
import csv
import re
from pathlib import Path

from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError


URL = "https://www.yagoonara.com/players/records?year=2025"
OUTPUT_FILE = Path(__file__).with_name("kbo_2025_hitter_records.csv")

PAGE_PATTERN = re.compile(r"(?<![\d.])(\d+)\s*/\s*(\d+)(?![\d.])")


def get_page_state(body_text):
    """페이지 본문에서 '1 / 3' 형태의 페이지 표시를 찾습니다."""
    normalized_text = " ".join(body_text.split())
    matches = PAGE_PATTERN.findall(normalized_text)

    if not matches:
        return None

    return matches[-1]


async def read_table_rows(page):
    """현재 화면의 기록표 행을 읽습니다."""
    return await page.locator("table tr").evaluate_all(r"""
        trs => trs.map(tr =>
            Array.from(tr.querySelectorAll("th, td"))
                .map(cell =>
                    cell.innerText.replace(/\s+/g, " ").trim()
                )
        ).filter(row => row.length > 0)
    """)


async def main():
    async with async_playwright() as p:
        # 브라우저 화면을 띄워 진행 상황을 확인합니다.
        browser = await p.chromium.launch(headless=False)

        try:
            page = await browser.new_page()

            response = await page.goto(
                URL,
                wait_until="domcontentloaded",
                timeout=60000,
            )

            print("응답 상태:", response.status if response else "응답 없음")
            print("페이지 제목:", await page.title())
            print("현재 주소:", page.url)

            # 표가 페이지에 만들어질 때까지 기다립니다.
            try:
                await page.locator("table tr").first.wait_for(
                    state="attached",
                    timeout=60000,
                )
            except PlaywrightTimeoutError:
                print("표를 찾지 못했습니다.")
                print(
                    "페이지 내용:",
                    (await page.locator("body").inner_text())[:1500],
                )
                raise

            headers = None
            all_rows = []
            page_number = 1

            while True:
                rows = await read_table_rows(page)

                if not rows:
                    raise RuntimeError(
                        f"{page_number}페이지에서 표 행을 읽지 못했습니다."
                    )

                if headers is None:
                    headers = rows[0]

                # 첫 행은 열 제목이므로 선수 기록만 추가합니다.
                all_rows.extend(rows[1:])
                print(f"{page_number}페이지 수집 완료: {len(rows) - 1}행")

                next_button = page.get_by_role(
                    "button",
                    name="다음",
                    exact=True,
                )

                # 다음 버튼이 없거나 비활성화되면 마지막 페이지입니다.
                if await next_button.count() == 0:
                    break

                if not await next_button.is_enabled():
                    break

                body_before = await page.locator("body").inner_text()
                page_state_before = get_page_state(body_before)

                first_row_before = tuple(rows[1]) if len(rows) > 1 else None

                print("다음 페이지로 이동합니다.")
                await next_button.click(timeout=10000)

                moved = False

                # 페이지 번호 또는 첫 선수 행이 바뀌는지 최대 9초 확인합니다.
                for _ in range(30):
                    await page.wait_for_timeout(300)

                    body_after = await page.locator("body").inner_text()
                    page_state_after = get_page_state(body_after)
                    rows_after = await read_table_rows(page)

                    first_row_after = (
                        tuple(rows_after[1])
                        if len(rows_after) > 1
                        else None
                    )

                    page_changed = (
                        page_state_before is not None
                        and page_state_after is not None
                        and page_state_after != page_state_before
                    )

                    first_row_changed = (
                        first_row_before is not None
                        and first_row_after is not None
                        and first_row_after != first_row_before
                    )

                    if page_changed or first_row_changed:
                        moved = True

                        if page_state_after:
                            print(
                                f"{page_state_after[0]} / "
                                f"{page_state_after[1]} 페이지로 이동했습니다."
                            )
                        else:
                            print("다음 페이지의 기록을 확인했습니다.")

                        break

                if not moved:
                    raise RuntimeError(
                        "다음 버튼을 눌렀지만 페이지나 선수 기록이 바뀌지 않았습니다. "
                        "브라우저 화면에서 다음 버튼이 눌렸는지 확인해 주세요."
                    )

                page_number += 1

            if not headers:
                raise RuntimeError("표의 열 제목을 찾지 못했습니다.")

            # 완전히 동일한 행이 중복된 경우 한 번만 저장합니다.
            unique_rows = []
            seen_rows = set()

            for row in all_rows:
                row_key = tuple(row)

                if row_key not in seen_rows:
                    seen_rows.add(row_key)
                    unique_rows.append(row)

            # 엑셀에서 한글이 깨지지 않도록 UTF-8 BOM으로 저장합니다.
            with open(
                OUTPUT_FILE,
                "w",
                newline="",
                encoding="utf-8-sig",
            ) as file:
                writer = csv.writer(file)
                writer.writerow(headers)
                writer.writerows(unique_rows)

            print()
            print(f"수집한 기록: {len(unique_rows)}행")
            print(f"저장 위치: {OUTPUT_FILE}")

        finally:
            # 브라우저는 수집과 저장이 끝난 뒤 닫습니다.
            await browser.close()


asyncio.run(main())