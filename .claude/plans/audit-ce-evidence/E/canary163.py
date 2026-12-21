import os, sys, pytest
class P:
    def pytest_runtest_setup(self, item):
        if os.environ.get("MUT163"):
            item.module._perf_budget_s = lambda: 2.0
        print("BUDGET", item.module._perf_budget_s(), "| coverage in sys.modules:", "coverage" in sys.modules)
sys.exit(pytest.main(["tests/test_entropy_stopwords.py", "-k", "perf", "-p", "no:cacheprovider", "-q", "-s", *sys.argv[1:]], plugins=[P()]))
