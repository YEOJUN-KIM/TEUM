"""Run UX regressions with outbound sockets blocked; model responses are MockTransport fixtures.

Does not run credential-manager or installer tests. Real DB fingerprint is checked by testguard.
"""
import ipaddress
import socket
import sys
import unittest

import testguard

_connect = socket.socket.connect
_connect_ex = socket.socket.connect_ex


def local_address(address):
    if not isinstance(address, tuple):  # local pipe / Unix domain socket
        return True
    host = address[0]
    if host == 'localhost':
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def connect(sock, address):
    if not local_address(address):
        raise AssertionError('UX tests blocked an outbound socket')
    return _connect(sock, address)


def connect_ex(sock, address):
    if not local_address(address):
        raise AssertionError('UX tests blocked an outbound socket')
    return _connect_ex(sock, address)


socket.socket.connect = connect
socket.socket.connect_ex = connect_ex

if __name__ == '__main__':
    modules = sys.argv[1:] or ['verify_catalog', 'verify_refill', 'verify_ux', 'verify_batch', 'verify_extra', 'verify_theory',
                             'verify_dictionary', 'verify_tutor', 'verify_backup', 'verify']
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromNames(modules))
    testguard.assert_real_db_unchanged()
    print('Real DB unchanged; outbound sockets blocked; tutor provider uses MockTransport.')
    raise SystemExit(0 if result.wasSuccessful() else 1)
