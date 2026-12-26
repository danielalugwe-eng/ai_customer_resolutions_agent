import pytest

from qa.milestone_1.conftest import Shopper
from qa.milestone_1.conftest import qa_environment as qa_environment


@pytest.fixture
def buyer(qa_environment):
    customer = Shopper(qa_environment["app"])
    customer.register()
    yield customer
    customer.close()
