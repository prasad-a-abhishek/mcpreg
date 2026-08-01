# mcpreg — benchmark results

Environment: Python 3.11.15, mcp 2.0.0, Linux 6.12 x86_64.
Method: 50 iterations per workload, `time.perf_counter()`.
Wrapped = via the wrap() interface (the typical use).
Direct = bypassing wrap() and calling the introspection helpers
against the same target — the theoretical floor.

| Workload | Tools | Wrapped mean (ms) | Wrapped p95 (ms) | Direct mean (ms) | Direct p95 (ms) |
|----------|------:|------------------:|-----------------:|-----------------:|----------------:|
| mcpreg/list (n=10) | 10 | 0.0664 | 0.0922 | 0.0450 | 0.0621 |
| mcpreg/get (n=10) | 10 | 0.0487 | 0.0561 | 0.0428 | 0.0553 |
| mcpreg/query (n=10) | 10 | 0.0558 | 0.0678 | 0.0455 | 0.0536 |
| mcpreg/list (n=100) | 100 | 0.2201 | 0.2642 | 0.1323 | 0.1471 |
| mcpreg/get (n=100) | 100 | 0.1379 | 0.1599 | 0.1370 | 0.1550 |
| mcpreg/query (n=100) | 100 | 0.1846 | 0.1995 | 0.1603 | 0.1773 |
