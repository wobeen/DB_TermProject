# v2 결과 요약 (val → test)

- 값은 코호트(스냅샷 x 포지션군) 평균이다. 각 칸은 `val → test`.
- S1 가중치는 rolling origin으로 보정한다. 기준점 as_of = A마다 결과 창 끝이 A 이하인 train 이전 기준점(bt/w2013~2017)만 쓴다.
- 구 결과(static)는 2020-07-01까지 끝나는 train 결과로 한 번 보정한 값이다. val/test 기준점에 미래 정보가 섞였다.
- growth 점수(S2+S3)는 S1을 쓰지 않으므로 두 방식의 값이 같다. 기준선은 보정이 없어 다시 돌려도 같다(`baselines_val_test_rerun.json`).

## summer

| 방법 | level AP | level P@10 | growth ρ | growth P@10 |
|---|---|---|---|---|
| **v2 final**: level = 시장가치 내림차순(val 선택), growth = S2+S3 | 0.619 → 0.765 | 0.433 → 0.455 | 0.230 → 0.217 | 0.175 → 0.250 |
| S1 level (설명용) + S2+S3, **수정** rolling origin 보정 | 0.565 → 0.624 | 0.450 → 0.355 | 0.230 → 0.217 | 0.175 → 0.250 |
| S1 level + S2+S3, 구 결과(static 보정, 누수) | 0.567 → 0.602 | 0.433 → 0.364 | 0.230 → 0.217 | 0.175 → 0.250 |
| random (10 seeds) | 0.064 → 0.093 | 0.040 → 0.049 | -0.016 → 0.007 | 0.073 → 0.093 |
| market value desc | 0.619 → 0.765 | 0.433 → 0.455 | -0.171 → -0.152 | 0.013 → 0.000 |
| market value asc (cheap) | 0.027 → 0.030 | 0.000 → 0.000 | 0.171 → 0.152 | 0.163 → 0.117 |
| v1 similarity def1 (summer only) | 0.294 → 0.330 | 0.217 → 0.191 | -0.063 → -0.009 | 0.025 → 0.033 |
| v1 similarity def2 (summer only) | 0.274 → 0.363 | 0.250 → 0.218 | -0.069 → -0.061 | 0.013 → 0.025 |

test 코호트 수: level 11, growth 12.

## winter

| 방법 | level AP | level P@10 | growth ρ | growth P@10 |
|---|---|---|---|---|
| **v2 final**: level = 시장가치 내림차순(val 선택), growth = S2+S3 | 0.565 → 0.812 | 0.383 → 0.443 | 0.249 → 0.354 | 0.325 → 0.319 |
| S1 level (설명용) + S2+S3, **수정** rolling origin 보정 | 0.566 → 0.635 | 0.383 → 0.386 | 0.249 → 0.354 | 0.325 → 0.319 |
| S1 level + S2+S3, 구 결과(static 보정, 누수) | 0.517 → 0.609 | 0.367 → 0.386 | 0.249 → 0.354 | 0.325 → 0.319 |
| random (10 seeds) | 0.064 → 0.089 | 0.050 → 0.044 | -0.032 → 0.011 | 0.073 → 0.096 |
| market value desc | 0.565 → 0.812 | 0.383 → 0.443 | -0.101 → -0.247 | 0.025 → 0.019 |
| market value asc (cheap) | 0.026 → 0.028 | 0.000 → 0.000 | 0.101 → 0.247 | 0.212 → 0.219 |
| v1 similarity def1 (summer only) | - → - | - → - | - → - | - → - |
| v1 similarity def2 (summer only) | - → - | - → - | - → - | - → - |

test 코호트 수: level 14, growth 16.

## all

| 방법 | level AP | level P@10 | growth ρ | growth P@10 |
|---|---|---|---|---|
| **v2 final**: level = 시장가치 내림차순(val 선택), growth = S2+S3 | 0.592 → 0.791 | 0.408 → 0.448 | 0.239 → 0.296 | 0.250 → 0.289 |
| S1 level (설명용) + S2+S3, **수정** rolling origin 보정 | 0.565 → 0.630 | 0.417 → 0.372 | 0.239 → 0.296 | 0.250 → 0.289 |
| S1 level + S2+S3, 구 결과(static 보정, 누수) | 0.542 → 0.606 | 0.400 → 0.376 | 0.239 → 0.296 | 0.250 → 0.289 |
| random (10 seeds) | 0.064 → 0.091 | 0.045 → 0.046 | -0.024 → 0.009 | 0.073 → 0.094 |
| market value desc | 0.592 → 0.791 | 0.408 → 0.448 | -0.136 → -0.206 | 0.019 → 0.011 |
| market value asc (cheap) | 0.027 → 0.029 | 0.000 → 0.000 | 0.136 → 0.206 | 0.188 → 0.175 |
| v1 similarity def1 (summer only) | 0.294 → 0.330 | 0.217 → 0.191 | -0.063 → -0.009 | 0.025 → 0.033 |
| v1 similarity def2 (summer only) | 0.274 → 0.363 | 0.250 → 0.218 | -0.069 → -0.061 | 0.013 → 0.025 |

test 코호트 수: level 25, growth 28.

## 골든 세트 (점검 전용)

- 최종(level = 시장가치): golden (chosen bases): level score positives median top 11.5% (11/24 in top 10%), controls 16.4% (1/5); growth score positives 48.5%, undervalued cases 39.2% (0/6), controls 47.2% | market value: positives 11.5%, undervalued 37.4%, controls 16.5%
- S1 rolling(설명용 level 점수): golden (chosen bases): level score positives median top 9.2% (13/24 in top 10%), controls 22.4% (2/5); growth score positives 48.5%, undervalued cases 39.2% (0/6), controls 47.2% | market value: positives 11.5%, undervalued 37.4%, controls 16.5%
