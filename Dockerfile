FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir piper-tts==1.3.0 onnxruntime==1.32.0 numpy==2.5.5
COPY flaix_voice.py ./
RUN python flaix_voice.py --download /app/voice
COPY server.py SofaParty.html ./
ENV PORT=8080 FLAIX_MODEL=/app/voice/joe.onnx OMP_NUM_THREADS=1
EXPOSE 8080
USER 65534
CMD ["python","server.py"]
