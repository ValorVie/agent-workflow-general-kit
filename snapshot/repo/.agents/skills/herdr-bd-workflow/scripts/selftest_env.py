"""建立自測子程序所需的最小環境。"""
import os


def test_environment():
    return {key: os.environ[key] for key in ('PATH', 'HOME', 'LANG') if key in os.environ}
