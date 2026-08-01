# mcpreg — benchmark results

Environment: Python 3.11.15, mcp 2.0.0, Linux 6.12 x86_64.
Method: 50 iterations per workload, `time.perf_counter()`.
Wrapped = via the wrap() interface (the typical use).
Direct = bypassing wrap() and calling the introspection helpers
against the same target — the theoretical floor.

| Workload | Tools | Wrapped mean (ms) | Wrapped p95 (ms) | Direct mean (ms) | Direct p95 (ms) |
|----------|------:|------------------:|-----------------:|-----------------:|----------------:|
| mcpreg/list (n=10) | 10 | 0.0670 | 0.1013 | 0.0472 | 0.0677 |
| mcpreg/get (n=10) | 10 | 0.0514 | 0.0660 | 0.0448 | 0.0574 |
| mcpreg/query (n=10) | 10 | 0.0569 | 0.0674 | 0.0471 | 0.0576 |
| mcpreg/list (n=100) | 100 | 0.2170 | 0.2403 | 0.1380 | 0.1509 |
| mcpreg/get (n=100) | 100 | 0.1438 | 0.1634 | 0.1391 | 0.1540 |
| mcpreg/query (n=100) | 100 | 0.1868 | 0.2256 | 0.1583 | 0.1761 |
