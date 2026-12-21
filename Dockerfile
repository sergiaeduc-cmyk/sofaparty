FROM python:3.12-slim
WORKDIR /app
COPY server.py SofaParty.html ./
ENV PORT=8080
EXPOSE 8080
USER 65534
CMD ["python","server.py"]
