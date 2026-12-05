# Lambda container image for all four rbncompare functions (API, ingest, analysis, monthly report).
# Each function picks its entry point with ImageConfig.Command in template.yaml.
FROM public.ecr.aws/lambda/python:3.12

ENV MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp/matplotlib \
    PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ${LAMBDA_TASK_ROOT}/
# Build matplotlib's font cache into the image so the first chart in a cold start isn't slow.
RUN MPLCONFIGDIR=/opt/mplcache python -c "import matplotlib.pyplot" && chmod -R a+rX /opt/mplcache
ENV MPLCONFIGDIR=/opt/mplcache

CMD ["handler.api"]
