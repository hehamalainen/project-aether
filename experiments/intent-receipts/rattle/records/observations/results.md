# PostgreSQL receipt replay

The token comparison covers existing proposals with correct answers on both paths. Each receipt is paired with list queries on the same repository state. Counts use o200k_base on response bodies. A correct answer identifies the revision or current proposal status. The list filter retains only recovered facts.

| Arm | Matched / existing | Lists | Receipt | Locally filtered lists | Reduction vs lists | State match |
|---|---:|---:|---:|---:|---:|---|
| rattle | 66/66 | 42,971 | 7,606 | 1,519 | 82.30% | yes |

| Arm | Related promotion evidence | Failed gate records | False success flags | Revision 1 after 101 commits | Old head flags |
|---|---:|---:|---:|---|---:|
| rattle | 42/42 | 6/6 | 0 | correct, direct | 0 |

Evidence counts include related exclusions. A correct status alone cannot explain which gate failed. The final column counts lookups whose dedicated evidence route returns a historical head still marked canonical. The repository head determines which revision is current. The history probe is excluded from the token comparison.
