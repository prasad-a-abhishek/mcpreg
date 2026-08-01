# mcpreg — benchmark results

Environment: Python 3.11.15, mcp 2.0.0, Linux 6.12 x86_64.
Method: 50 iterations per workload, `time.perf_counter()`.
Wrapped = via the wrap() interface (the typical use).
Direct = bypassing wrap() and calling the introspection helpers
against the same target — the theoretical floor.

| Workload | Tools | Wrapped mean (ms) | Wrapped p95 (ms) | Direct mean (ms) | Direct p95 (ms) |
|----------|------:|------------------:|-----------------:|-----------------:|----------------:|
| mcpreg/list (n=10) | 10 | 0.0644 | 0.0952 | 0.0443 | 0.0577 |
| mcpreg/get (n=10) | 10 | 0.0521 | 0.0689 | 0.0428 | 0.0598 |
| mcpreg/query (n=10) | 10 | 0.0548 | 0.0589 | 0.0456 | 0.0544 |
| mcpreg/list (n=100) | 100 | 0.2153 | 0.2490 | 0.1355 | 0.1531 |
| mcpreg/get (n=100) | 100 | 0.1385 | 0.1531 | 0.1357 | 0.1561 |
| mcpreg/query (n=100) | 100 | 0.2106 | 0.2591 | 0.1648 | 0.1839 |
