FROM public.ecr.aws/lambda/python:3.12

# Pin the FFmpeg release asset and verify its SHA-256 before installing it.
# The selected artifact is the upstream LGPL static build, not a GPL variant.
ARG FFMPEG_RELEASE_TAG=autobuild-2026-12-30-12-43
ARG FFMPEG_ARCHIVE=ffmpeg-N-131207-gda8c815cd5-linux64-lgpl.tar.xz
ARG FFMPEG_SHA256=b024b47b43278a461f17012cc539702bd69ecc597001033ecb839f05ea3eafed

RUN dnf install -y tar xz \
    && dnf clean all \
    && rm -rf /var/cache/dnf

RUN set -eux; \
    curl --fail --location --retry 3 \
      "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/${FFMPEG_RELEASE_TAG}/${FFMPEG_ARCHIVE}" \
      --output /tmp/ffmpeg.tar.xz; \
    echo "${FFMPEG_SHA256}  /tmp/ffmpeg.tar.xz" | sha256sum --check -; \
    mkdir -p /tmp/ffmpeg /usr/share/licenses/ffmpeg; \
    tar -xJf /tmp/ffmpeg.tar.xz --directory /tmp/ffmpeg --strip-components=1; \
    install -m 0755 /tmp/ffmpeg/bin/ffmpeg /usr/local/bin/ffmpeg; \
    install -m 0755 /tmp/ffmpeg/bin/ffprobe /usr/local/bin/ffprobe; \
    cp -a /tmp/ffmpeg/. /usr/share/licenses/ffmpeg/; \
    ffmpeg -version; \
    ffprobe -version; \
    rm -rf /tmp/ffmpeg /tmp/ffmpeg.tar.xz

COPY requirements.txt ${LAMBDA_TASK_ROOT}/requirements.txt
RUN python -m pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

RUN mkdir -p ${LAMBDA_TASK_ROOT}/backend
COPY backend/app.py backend/media_acoustic_qa.py backend/media_decoder.py backend/media_inspection.py backend/media_malware_gate.py backend/media_signature.py backend/media_worker.py ${LAMBDA_TASK_ROOT}/backend/

ENV PYTHONPATH=${LAMBDA_TASK_ROOT}

# Verify the package imports during image build; AWS runtime variables are
# placeholders here and are replaced by the SAM function environment.
RUN TABLE_NAME=build-placeholder MEDIA_BUCKET=build-placeholder AWS_DEFAULT_REGION=us-east-1 \
    python -c "import webrtcvad; from backend.media_worker import lambda_handler; print('worker import and WebRTC VAD ok')"

CMD ["backend.media_worker.lambda_handler"]
