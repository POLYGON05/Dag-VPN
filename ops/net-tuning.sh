#!/bin/bash
# Тюнинг TCP для VPN-узлов: большие буферы (высокий BDP), BBR, MTU-пробинг.
set -e

cat > /etc/sysctl.d/99-dag-net.conf <<'EOF'
# DAG VPN: сетевой тюнинг для высоких RTT и потерь (мобильные сети РФ)
net.core.rmem_max = 16777216
net.core.wmem_max = 16777216
net.ipv4.tcp_rmem = 4096 87380 16777216
net.ipv4.tcp_wmem = 4096 65536 16777216
net.core.netdev_max_backlog = 16384
net.ipv4.tcp_mtu_probing = 1
net.ipv4.tcp_slow_start_after_idle = 0
net.ipv4.tcp_congestion_control = bbr
EOF

# bbr может быть не загружен (на RU-узле его не было)
modprobe tcp_bbr 2>/dev/null || true
grep -q '^tcp_bbr$' /etc/modules-load.d/*.conf 2>/dev/null || echo tcp_bbr > /etc/modules-load.d/dag-bbr.conf

sysctl -p /etc/sysctl.d/99-dag-net.conf >/dev/null

echo "  congestion: $(sysctl -n net.ipv4.tcp_congestion_control)"
echo "  rmem_max:   $(sysctl -n net.core.rmem_max)"
echo "  wmem_max:   $(sysctl -n net.core.wmem_max)"
echo "  tcp_rmem:   $(sysctl -n net.ipv4.tcp_rmem)"
echo "  tcp_wmem:   $(sysctl -n net.ipv4.tcp_wmem)"
echo "  mtu_probing:$(sysctl -n net.ipv4.tcp_mtu_probing)"
