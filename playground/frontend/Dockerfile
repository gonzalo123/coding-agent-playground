FROM node:24.13.0-alpine AS build
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
# Optional build secret `extra_ca`: a PEM bundle for networks that intercept TLS
# (docker build --secret id=extra_ca,src=ca.pem ...). Never stored in the image.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi \
 && corepack enable \
 && pnpm install --frozen-lockfile
COPY . .
RUN pnpm build

FROM nginx:1.28.0-alpine
ENV NGINX_ENVSUBST_FILTER=PREVIEW_PUBLIC_HOST
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
