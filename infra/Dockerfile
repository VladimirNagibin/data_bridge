# Образы инфраструктуры: шлюз (nginx) и агент доставки логов (vector).
#   docker build -f infra/Dockerfile --target production -t data_bridge_gateway .
#   docker build -f infra/Dockerfile --target vector     -t data_bridge_gateway_logs .

FROM nginx:1.27-alpine AS production

RUN apk add --no-cache curl

COPY infra/nginx.conf /etc/nginx/conf.d/default.conf
COPY infra/nginx-log-format.conf /etc/nginx/conf.d/00-log-format.conf
COPY infra/index.html /usr/share/nginx/html/index.html

RUN mkdir -p /var/log/nginx && chown -R nginx:nginx /var/log/nginx

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD curl -fsS http://127.0.0.1/healthz || exit 1

CMD ["nginx", "-g", "daemon off;"]

FROM timberio/vector:0.48.0-alpine AS vector

COPY infra/vector-nginx.yaml /etc/vector/vector.yaml

CMD ["--config", "/etc/vector/vector.yaml"]
