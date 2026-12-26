# PostgreSQL receipt replay

The token comparison covers existing proposals with correct answers on both paths. Each receipt is paired with list queries on the same repository state. Counts use o200k_base on response bodies. A correct answer identifies the revision or current proposal status. The list filter retains only recovered facts.

| Arm | Matched / existing | Lists | Receipt | Locally filtered lists | Reduction vs lists | State match |
|---|---:|---:|---:|---:|---:|---|
| codex-conventional | 66/66 | 42,729 | 27,211 | 1,498 | 36.32% | yes |
| codex-verified | 66/66 | 42,825 | 4,987 | 1,503 | 88.35% | yes |
| formal-repair | 66/66 | 42,833 | 7,593 | 1,500 | 82.27% | yes |
| google-conventional | 66/66 | 42,607 | 19,788 | 1,482 | 53.56% | yes |
| google-verified | 66/66 | 43,045 | 14,364 | 1,499 | 66.63% | yes |
| resolved | 66/66 | 42,692 | 7,563 | 1,517 | 82.28% | yes |
| review-repair | 66/66 | 42,786 | 6,120 | 1,536 | 85.70% | yes |
| reviewed | 66/66 | 42,667 | 6,084 | 1,519 | 85.74% | yes |

| Arm | Related promotion evidence | Failed gate records | False success flags | Revision 1 after 101 commits | Old head flags |
|---|---:|---:|---:|---|---:|
| codex-conventional | 42/42 | 0/6 | 0 | correct, inline | unavailable |
| codex-verified | 33/42 | 0/6 | 0 | correct, evidence missing from list | unavailable |
| formal-repair | 42/42 | 6/6 | 0 | correct, direct | 0 |
| google-conventional | 42/42 | 6/6 | 0 | correct, direct | 7 |
| google-verified | 42/42 | 0/6 | 0 | correct, expanded | 7 |
| resolved | 42/42 | 0/6 | 0 | correct, direct | 7 |
| review-repair | 42/42 | 6/6 | 0 | correct, direct | 7 |
| reviewed | 42/42 | 0/6 | 0 | correct, direct | 7 |

Evidence counts include related exclusions. A correct status alone cannot explain which gate failed. The final column counts lookups whose dedicated evidence route returns a historical head still marked canonical. The repository head determines which revision is current. The history probe is excluded from the token comparison.
