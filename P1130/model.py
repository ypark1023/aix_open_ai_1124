"""KBO 2027 hitter salary estimate using the workbook's 2025/2026 data.

Input workbook must contain these sheets and columns:
  - 2025 타자 기록
  - 2026 연봉
  - 2026 타자 기록

Dependencies:
  pip install pandas numpy openpyxl

Example:
  python kbo_2027_salary_regression.py --input kbo_2027_salary_regression_model.xlsx

The script prints the fitted model and validation metrics, then writes a CSV
with 2027 estimates to the input workbook's folder unless --output is provided.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    import numpy as np
    import pandas as pd
except ImportError as exc:
    print("필요한 패키지를 설치하세요: pip install pandas numpy openpyxl", file=sys.stderr)
    raise SystemExit(1) from exc

FEATURES = ["PA", "wRC+", "Age"]


def normalize_name(value: object) -> str | None:
    """Normalize names such as '박찬호(1995)' to '박찬호'."""
    if pd.isna(value):
        return None
    return re.sub(r"\([^)]*\)", "", str(value)).strip().replace(" ", "")


def number(value: object) -> float | None:
    try:
        if pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def read_sources(path: Path):
    try:
        batting_2025 = pd.read_excel(path, sheet_name="2025 타자 기록")
        salaries_2026 = pd.read_excel(path, sheet_name="2026 연봉")
        batting_2026 = pd.read_excel(path, sheet_name="2026 타자 기록")
    except Exception as exc:
        raise RuntimeError(
            "엑셀 파일을 읽지 못했습니다. 지정 파일에 2025 타자 기록, "
            "2026 연봉, 2026 타자 기록 시트가 있는지 확인하세요."
        ) from exc

    required = {
        "2025 타자 기록": {"선수명", "팀명", "타석", "wRC+", "yWAR"},
        "2026 연봉": {"선수", "소속", "포지션", "나이", "연봉"},
        "2026 타자 기록": {"선수명", "팀명", "타석", "wRC+", "yWAR"},
    }
    for sheet_name, columns in required.items():
        frame = {
            "2025 타자 기록": batting_2025,
            "2026 연봉": salaries_2026,
            "2026 타자 기록": batting_2026,
        }[sheet_name]
        missing = columns - set(frame.columns)
        if missing:
            raise RuntimeError(f"'{sheet_name}' 시트에 열이 없습니다: {', '.join(sorted(missing))}")
    return batting_2025, salaries_2026, batting_2026


def make_salary_matcher(salaries: pd.DataFrame):
    hitters = salaries[salaries["포지션"].astype(str).str.strip() != "투수"].copy()
    hitters["_name_key"] = hitters["선수"].map(normalize_name)

    def match(name: str | None, team: object):
        if not name:
            return None
        candidates = hitters[hitters["_name_key"] == name]
        if len(candidates) == 1:
            return candidates.iloc[0]
        if len(candidates) > 1:
            same_team = candidates[candidates["소속"].astype(str).str.strip() == str(team).strip()]
            if len(same_team) == 1:
                return same_team.iloc[0]
        return None

    return match


def build_training_data(batting_2025: pd.DataFrame, salary_match):
    rows = []
    for _, row in batting_2025.iterrows():
        name = normalize_name(row["선수명"])
        salary = salary_match(name, row["팀명"])
        pa = number(row["타석"])
        wrc = number(row["wRC+"])
        war = number(row["yWAR"])
        actual_salary = number(salary["연봉"]) if salary is not None else None
        listed_age = number(salary["나이"]) if salary is not None else None
        if salary is None or None in (pa, wrc, war, actual_salary, listed_age) or actual_salary <= 0:
            continue
        rows.append({
            "선수명": name,
            "팀명(2025)": str(row["팀명"]),
            "팀명(2026 연봉)": str(salary["소속"]),
            "나이(학습연도)": listed_age - 1,
            "타석(2025)": pa,
            "wRC+(2025)": wrc,
            "실제 연봉(2026, 원)": actual_salary,
        })
    return pd.DataFrame(rows)


def fit_model(training: pd.DataFrame):
    if len(training) <= len(FEATURES) + 1:
        raise RuntimeError(f"회귀 학습 표본이 부족합니다: {len(training)}명")

    x = training[["타석(2025)", "wRC+(2025)", "나이(학습연도)"]].to_numpy(dtype=float)
    y = np.log(training["실제 연봉(2026, 원)"].to_numpy(dtype=float))
    means = x.mean(axis=0)
    stds = x.std(axis=0)
    stds[stds == 0] = 1.0
    z = (x - means) / stds
    design = np.column_stack([np.ones(len(z)), z])
    coefficients = np.linalg.lstsq(design, y, rcond=None)[0]
    fitted_log = design @ coefficients
    fitted_salary = np.exp(fitted_log)
    train_r2_log = 1 - np.sum((y - fitted_log) ** 2) / np.sum((y - y.mean()) ** 2)
    train_mae = np.mean(np.abs(training["실제 연봉(2026, 원)"].to_numpy() - fitted_salary))

    # Leave-one-out cross-validation: refit after excluding each player.
    loocv_salary = np.empty(len(y), dtype=float)
    for i in range(len(y)):
        keep = np.arange(len(y)) != i
        beta_i = np.linalg.lstsq(design[keep], y[keep], rcond=None)[0]
        loocv_salary[i] = np.exp(design[i] @ beta_i)
    actual_salary = training["실제 연봉(2026, 원)"].to_numpy(dtype=float)
    loocv_mae = np.mean(np.abs(loocv_salary - actual_salary))
    loocv_median_ape = np.median(np.abs(loocv_salary / actual_salary - 1))
    loocv_r2_log = 1 - np.sum((np.log(loocv_salary) - y) ** 2) / np.sum((y - y.mean()) ** 2)

    metrics = {
        "학습 표본 수": len(training),
        "학습 R² (ln 연봉)": float(train_r2_log),
        "학습 평균 절대 오차(원)": float(train_mae),
        "LOOCV R² (ln 연봉)": float(loocv_r2_log),
        "LOOCV 평균 절대 오차(원)": float(loocv_mae),
        "LOOCV 중앙 절대 오차율": float(loocv_median_ape),
    }
    return means, stds, coefficients, metrics


def make_forecasts(batting_2026: pd.DataFrame, salary_match, means, stds, coefficients):
    rows = []
    for _, row in batting_2026.iterrows():
        name = normalize_name(row["선수명"])
        salary = salary_match(name, row["팀명"])
        pa = number(row["타석"])
        wrc = number(row["wRC+"])
        war = number(row["yWAR"])
        actual_salary = number(salary["연봉"]) if salary is not None else None
        listed_age = number(salary["나이"]) if salary is not None else None
        if salary is None or None in (pa, wrc, war, actual_salary, listed_age) or actual_salary <= 0:
            continue

        age_2027 = listed_age + 1
        x = np.array([pa, wrc, age_2027], dtype=float)
        z = (x - means) / stds
        predicted_salary = float(np.exp(coefficients[0] + np.dot(coefficients[1:], z)))
        rows.append({
            "선수명": name,
            "팀명": str(row["팀명"]),
            "포지션": str(salary["포지션"]),
            "나이(2027)": age_2027,
            "타석(2026)": pa,
            "wRC+(2026)": wrc,
            "yWAR(2026)": war,
            "실제 연봉(2026, 원)": actual_salary,
            "예측 연봉(2027, 원)": predicted_salary,
            "증감액(원)": predicted_salary - actual_salary,
            "증감률": predicted_salary / actual_salary - 1,
        })
    result = pd.DataFrame(rows)
    if not result.empty:
        result = result.sort_values("예측 연봉(2027, 원)", ascending=False).reset_index(drop=True)
        result.insert(0, "예측 순위", np.arange(1, len(result) + 1))
    return result


def print_report(training: pd.DataFrame, metrics: dict, coefficients: np.ndarray, predictions: pd.DataFrame):
    print("\n[학습 조건]")
    print(f"학습 표본: {metrics['학습 표본 수']}명")
    print("예측변수: 2025 타석, 2025 wRC+, 2025 나이")
    print("목표변수: 2026 연봉의 자연로그")
    print("모형: 표준화한 예측변수에 대한 OLS 선형회귀")
    print("\n[검증 지표]")
    print(f"학습 R² (ln 연봉): {metrics['학습 R² (ln 연봉)']:.3f}")
    print(f"LOOCV R² (ln 연봉): {metrics['LOOCV R² (ln 연봉)']:.3f}")
    print(f"LOOCV 평균 절대 오차: {metrics['LOOCV 평균 절대 오차(원)']:,.0f}원")
    print(f"LOOCV 중앙 절대 오차율: {metrics['LOOCV 중앙 절대 오차율']:.1%}")
    print("\n[표준화 회귀계수]")
    print(f"절편: {coefficients[0]:.6f}")
    for name, value in zip(FEATURES, coefficients[1:]):
        print(f"{name}: {value:.6f}")
    print(f"\n2027년 예측 대상: {len(predictions)}명")
    if len(predictions):
        shown = predictions[["예측 순위", "선수명", "팀명", "실제 연봉(2026, 원)", "예측 연봉(2027, 원)", "증감률"]].head(15)
        print(shown.to_string(index=False, formatters={
            "실제 연봉(2026, 원)": lambda x: f"{x:,.0f}",
            "예측 연봉(2027, 원)": lambda x: f"{x:,.0f}",
            "증감률": lambda x: f"{x:.1%}",
        }))
    print("\n주의: 연봉 상위 100명 자료만 학습에 사용했습니다. 이전 연봉, FA 여부, 계약기간, 부상 등은 반영하지 않습니다.")
    print("LOOCV 오차를 고려해 개인 연봉 협상가가 아닌 참고용 추정치로 해석하세요.")


def main():
    parser = argparse.ArgumentParser(description="2027 KBO 타자 연봉 로그 선형회귀 추정")
    parser.add_argument(
        "--input", "-i", type=Path,
        default=Path(__file__).with_name("kbo_2027_salary_regression_model.xlsx"),
        help="원본 시트 3개가 포함된 .xlsx 파일 경로 (기본값: 스크립트와 같은 폴더의 kbo_2027_salary_regression_model.xlsx)",
    )
    parser.add_argument(
        "--output", "-o", type=Path, default=None,
        help="예측 CSV 저장 경로 (기본값: 입력 엑셀과 같은 폴더의 kbo_2027_salary_predictions.csv)",
    )
    args = parser.parse_args()
    input_path = args.input.expanduser().resolve()
    if not input_path.exists():
        raise SystemExit(f"입력 엑셀 파일을 찾을 수 없습니다: {input_path}\n--input 옵션으로 파일 경로를 지정하세요.")

    batting_2025, salaries_2026, batting_2026 = read_sources(input_path)
    match_salary = make_salary_matcher(salaries_2026)
    training = build_training_data(batting_2025, match_salary)
    means, stds, coefficients, metrics = fit_model(training)
    predictions = make_forecasts(batting_2026, match_salary, means, stds, coefficients)
    print_report(training, metrics, coefficients, predictions)

    output_path = args.output.expanduser().resolve() if args.output else input_path.with_name("kbo_2027_salary_predictions.csv")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    predictions.to_csv(output_path, index=False, encoding="utf-8-sig")
    print(f"\n예측 CSV 저장: {output_path}")


if __name__ == "__main__":
    main()
