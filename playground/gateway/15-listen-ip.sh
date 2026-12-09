#!/bin/sh
# Make nginx listen only on the ingress (compose) network address, never on the cap-* networks
# the backend attaches later: a sandbox must not reach the preview of another workspace.
# The address is selected by SUBNET (INGRESS_SUBNET, the fixed compose network), not by interface
# name: after a restart the engine may assign eth0 to a cap-* network. Fails if none matches.
set -eu
: "${INGRESS_SUBNET:?15-listen-ip: INGRESS_SUBNET is not set}"
ip=$(ip -4 -o route show | awk -v s="$INGRESS_SUBNET" '$1 == s { for (i = 1; i < NF; i++) if ($i == "src") { print $(i+1); exit } }')
[ -n "$ip" ] || { echo "15-listen-ip: no address in ingress subnet $INGRESS_SUBNET" >&2; exit 1; }
for port in 8101 8102 8103 8104 8105; do
    echo "listen $ip:$port;"
done > /etc/nginx/listen.conf
