#!/usr/bin/env bash
# usage: prom.sh '<promql>' [start end step]  (range if start given) via Grafana proxy
q=$1
if [ -n "$2" ]; then
  curl -s -u "$GRAFANA_AUTH" -G "http://127.0.0.1:13000/api/datasources/proxy/uid/prometheus/api/v1/query_range" --data-urlencode "query=$q" --data-urlencode "start=$2" --data-urlencode "end=$3" --data-urlencode "step=${4:-30}"
else
  curl -s -u "$GRAFANA_AUTH" -G "http://127.0.0.1:13000/api/datasources/proxy/uid/prometheus/api/v1/query" --data-urlencode "query=$q"
fi
