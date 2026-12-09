# Language model server, processor only. The official image is several GB of GPU libraries;
# the Alpine package is the same server. With a GPU use the official ollama/ollama image instead.
FROM alpine:3.25.0
RUN apk add --no-cache ollama=0.17.7-r1 \
 && adduser -D -H -u 10002 ollama \
 && mkdir /models && chown ollama:ollama /models
ENV HOME=/tmp OLLAMA_MODELS=/models OLLAMA_HOST=0.0.0.0:11434
USER 10002:10002
EXPOSE 11434
CMD ["ollama", "serve"]
