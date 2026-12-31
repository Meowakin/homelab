# CoreDNS plus a shell: its own image holds only the program, so Docker would
# have nothing to run a health check with (every stack needs one, see README).
FROM coredns/coredns:1.15.0 AS coredns

FROM busybox:1.37
COPY --from=coredns /coredns /coredns
# To check the certificate of the DNS servers it forwards to.
COPY --from=coredns /etc/ssl/certs /etc/ssl/certs
ENTRYPOINT ["/coredns"]
