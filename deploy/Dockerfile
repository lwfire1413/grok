FROM alpine:3.20

RUN apk add --no-cache wireguard-tools iptables ip6tables

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

VOLUME ["/config"]
EXPOSE 51820/udp

ENTRYPOINT ["/entrypoint.sh"]
