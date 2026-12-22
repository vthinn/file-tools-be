FROM node:24-bookworm-slim
WORKDIR /app
COPY server.mjs llama.mjs start.mjs ./
ENV HOST=0.0.0.0
USER node
EXPOSE 8080
CMD ["node", "start.mjs"]
