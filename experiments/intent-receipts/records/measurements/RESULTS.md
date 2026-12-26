# PostgreSQL receipt replay

The token comparison covers existing proposals with correct answers on both paths. Each receipt is paired with list queries on the same repository state. Counts use o200k_base on response bodies. A correct answer identifies the revision or current proposal status. The list filter retains only recovered facts.

| Arm | Matched / existing | Lists | Receipt | Locally filtered lists | Reduction vs lists | State match |
|---|---:|---:|---:|---:|---:|---|
| codex-conventional | 66/66 | 42,781 | 27,400 | 1,518 | 35.95% | yes |
| codex-verified | 66/66 | 42,894 | 4,947 | 1,477 | 88.47% | yes |
| formal-repair | 66/66 | 42,819 | 7,627 | 1,520 | 82.19% | yes |
| google-conventional | 66/66 | 42,884 | 19,987 | 1,523 | 53.39% | yes |
| google-verified | 66/66 | 42,722 | 14,322 | 1,512 | 66.48% | yes |
| resolved | 66/66 | 42,927 | 7,583 | 1,513 | 82.34% | yes |
| review-repair | 66/66 | 42,895 | 6,032 | 1,506 | 85.94% | yes |
| reviewed | 66/66 | 42,842 | 6,004 | 1,502 | 85.99% | yes |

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
