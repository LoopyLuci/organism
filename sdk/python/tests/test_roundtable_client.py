"""Majority matches the round table pass rule, and only loopback may be posted."""

from organism_sdk.roundtable_client import majority, submit


def test_majority_needs_more_than_half():
    assert majority({"a": "yes", "b": "yes", "c": "no"}) == ("yes", True)
    assert majority({}) == (None, False)


def test_a_tie_does_not_pass():
    _winner, passed = majority({"a": "yes", "b": "no"})
    assert passed is False


def test_other_hosts_are_refused_and_a_closed_loopback_stays_quiet():
    refused = submit({"a": "yes"}, url="http://example.com/vote")
    assert refused["reason"] == "refused"
    assert refused["delivered"] is False
    quiet = submit({"a": "yes", "b": "yes"}, url="http://127.0.0.1:9/vote")
    assert quiet["passed"] is True
    assert quiet["reason"] == "quiet"
    assert quiet["delivered"] is False
