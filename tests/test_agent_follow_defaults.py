"""Port of ``test_agent_follow_defaults`` of the reference client.

The reference checks that the three follow probabilities are 0.0 on the agent class, whichever initialiser built the
agent, so that the library path (``YClientBase``) never follows. YForum keeps the same defaults on ``ClientAgent`` and
reads them from the configuration only when it sets them.
"""

import pytest

from tests.support.client_stub import make_agent
from YForum.YClient.agent import ClientAgent

pytestmark = pytest.mark.unit


def test_follow_probabilities_default_to_zero_on_the_class():
    assert ClientAgent.probability_of_daily_follow == 0.0
    assert ClientAgent.probability_of_secondary_follow == 0.0
    assert ClientAgent.probability_of_follow_back == 0.0


def test_an_instance_without_the_attribute_set_reads_the_default():
    agent = ClientAgent.__new__(ClientAgent)
    assert agent.probability_of_secondary_follow == 0.0
    assert agent.probability_of_daily_follow == 0.0


def test_the_configuration_sets_them_and_absent_keys_leave_zero():
    agent = make_agent().configure({"probability_of_daily_follow": 0.1})
    assert agent.probability_of_daily_follow == 0.1
    assert agent.probability_of_secondary_follow == 0.0
    assert agent.probability_of_follow_back == 0.0
    assert ClientAgent.probability_of_daily_follow == 0.0  # the class is not changed by an instance
