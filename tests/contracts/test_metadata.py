"""
Test for API version metadata.
"""
from support_metadata import API_VERSION

def test_api_version():
    """Verify that the API version is set to 1.0.0"""
    assert API_VERSION == "1.0.0"
