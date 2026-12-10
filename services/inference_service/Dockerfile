# Inference service: FastAPI + DeepStream 9.2 + Triton (in-process) in one image.
FROM ghcr.io/nvidia/deepstream:9.2-triton-multiarch

# pyyaml: pyservicemaker imports it but the base image doesn't ship it.
# ffmpeg: fixes output timing for variable-frame-rate videos (run_pipeline.py).
# The base image strips some codec libraries ffmpeg links against; reinstall them.
RUN pip install --no-cache-dir --break-system-packages pyyaml \
    && apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && apt-get install -y --no-install-recommends --reinstall \
       libvpx9 libmp3lame0 libx264-164 libx265-199 libmpg123-0t64 libflac12t64 \
    && rm -rf /var/lib/apt/lists/*

# YOLOv8 output parser (C++), loaded by nvinferserver via custom_lib.
COPY pipeline/deepstream/parser /opt/traffic-sense/parser
RUN make -C /opt/traffic-sense/parser

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --break-system-packages -r requirements.txt

# Service code, DeepStream configs and Triton models.
COPY . .

EXPOSE 8004
CMD ["python3", "app.py"]
