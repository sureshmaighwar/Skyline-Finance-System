import os
import sys
import django

os.chdir(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.getcwd())
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from django.test.utils import get_runner
from django.conf import settings

TestRunner = get_runner(settings)
test_runner = TestRunner(verbosity=2, keepdb=True)
failures = test_runner.run_tests(["core.tests.test_bank_services.ForeignAccountCumulativeBalanceTests"])
sys.exit(bool(failures))
