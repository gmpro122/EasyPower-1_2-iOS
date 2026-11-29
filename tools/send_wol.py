"""
Test Wake-on-LAN vanaf een andere computer (zonder de telefoon):
    python tools/send_wol.py AA:BB:CC:DD:EE:FF [broadcast-adres]
Staat de pc uit en gaat hij aan? Dan werkt Wake-on-LAN, en werkt de telefoon-app ook.
"""
import socket
import sys

mac = sys.argv[1].replace("-", ":").split(":")
if len(mac) != 6:
    sys.exit("Gebruik: python send_wol.py AA:BB:CC:DD:EE:FF [192.168.1.255]")
raw = bytes(int(x, 16) for x in mac)
packet = b"\xff" * 6 + raw * 16
targets = ["255.255.255.255"] + sys.argv[2:3]
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
for t in targets:
    for port in (9, 7):
        s.sendto(packet, (t, port))
print("Wekpakket verstuurd naar", ", ".join(targets))
