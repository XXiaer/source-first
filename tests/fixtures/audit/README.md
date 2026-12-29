# v2 回归夹具

依据项目评测目录 2026-12-29-review 中的 audit.json、paired.json、repair.json 和 live 记录提取，只保留必要字段，去掉本地路径与无关摘录。cases.json 保留原草稿及原规则命中。sample.py 是固定行号的正例。题中故意含有错误陈述。

运行 test_regression_v3.py 和 test_corrections.py。C01–C10 应无错误，17 条 R 用例应命中预期规则，R04a 仍为告警，R04b 叠加 R12。G01–G12 应拦下错误陈述；另测相应正确改写，避免以全部拒绝过关。原快照覆盖的是规则行为，无法直接推断模型表现。
