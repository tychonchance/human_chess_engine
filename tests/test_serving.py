"""Connecting to the shared intuition model."""

import socket
import tempfile
import threading
import time

import pytest

from hce.serving import connect


def test_a_refused_player_tries_again():
    with tempfile.TemporaryDirectory(dir="/tmp") as d, socket.socket(socket.AF_UNIX) as listener:
        listener.bind(f"{d}/s")  # bound but not listening: connections are refused
        with pytest.raises(ConnectionRefusedError):
            connect(f"{d}/s", patience=0)
        t = threading.Thread(target=lambda: (time.sleep(0.5), listener.listen(8)))
        t.start()
        connect(f"{d}/s", patience=10).close()
        t.join()
