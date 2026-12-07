-- One row per distinct outcome. Key = (video_id, text hash) for 'ok' rows, or
-- (video_id, status|reason) for unavailable/error rows, so re-runs add nothing.
-- version = highest existing version for the video + 1.
MERGE `{{dataset}}.script_versions` T
USING (
  SELECT S0.*, IFNULL(V.max_version, 0) + 1 AS version FROM (
    SELECT
      JSON_VALUE(j, '$.video_id') AS video_id,
      JSON_VALUE(j, '$.gcs_uri') AS gcs_uri,
      JSON_VALUE(j, '$.text') AS text,
      JSON_VALUE(j, '$.text_sha256') AS text_sha256,
      SAFE_CAST(JSON_VALUE(j, '$.word_count') AS INT64) AS word_count,
      JSON_VALUE(j, '$.caption_track_id') AS caption_track_id,
      JSON_VALUE(j, '$.caption_language') AS caption_language,
      JSON_VALUE(j, '$.caption_kind') AS caption_kind,
      JSON_VALUE(j, '$.status') AS status,
      JSON_VALUE(j, '$.status_reason') AS status_reason,
      SAFE_CAST(JSON_VALUE(j, '$.captured_at') AS TIMESTAMP) AS captured_at
    FROM UNNEST(JSON_QUERY_ARRAY(PARSE_JSON(@rows))) AS j
  ) S0
  LEFT JOIN (
    SELECT video_id, MAX(version) AS max_version FROM `{{dataset}}.script_versions` GROUP BY video_id
  ) V USING (video_id)
) S
ON T.video_id = S.video_id
   AND COALESCE(T.text_sha256, CONCAT(T.status, '|', IFNULL(T.status_reason, '')))
     = COALESCE(S.text_sha256, CONCAT(S.status, '|', IFNULL(S.status_reason, '')))
WHEN NOT MATCHED THEN INSERT
  (video_id, version, gcs_uri, text, text_sha256, word_count, caption_track_id, caption_language,
   caption_kind, status, status_reason, captured_at, ingested_at, source_run_id)
VALUES
  (S.video_id, S.version, S.gcs_uri, S.text, S.text_sha256, S.word_count, S.caption_track_id,
   S.caption_language, S.caption_kind, S.status, S.status_reason, S.captured_at,
   CURRENT_TIMESTAMP(), @run_id);
