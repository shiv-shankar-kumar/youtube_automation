-- Insert a thumbnail row only if this (video_id, sha256) is new. A new hash for a known video
-- gets the next version number; an unchanged hash is a no-op, so re-runs are safe.
MERGE `{{dataset}}.dim_thumbnail` T
USING (
 SELECT S0.*, IFNULL(V.max_version, 0) + 1 AS version FROM (
  SELECT
    JSON_VALUE(j, '$.video_id') AS video_id,
    JSON_VALUE(j, '$.gcs_uri') AS gcs_uri,
    JSON_VALUE(j, '$.sha256') AS sha256,
    JSON_VALUE(j, '$.phash') AS phash,
    SAFE_CAST(JSON_VALUE(j, '$.width') AS INT64) AS width,
    SAFE_CAST(JSON_VALUE(j, '$.height') AS INT64) AS height,
    JSON_VALUE(j, '$.source_url') AS source_url,
    SAFE_CAST(JSON_VALUE(j, '$.captured_at') AS TIMESTAMP) AS captured_at
  FROM UNNEST(JSON_QUERY_ARRAY(PARSE_JSON(@rows))) AS j
) S0
LEFT JOIN (
  SELECT video_id, MAX(version) AS max_version FROM `{{dataset}}.dim_thumbnail` GROUP BY video_id
) V USING (video_id)
) S
ON T.video_id = S.video_id AND T.sha256 = S.sha256
WHEN NOT MATCHED THEN INSERT
  (video_id, version, gcs_uri, sha256, phash, width, height, source_url, captured_at,
   ingested_at, source_run_id)
VALUES
  (S.video_id,
   S.version,
   S.gcs_uri, S.sha256, S.phash, S.width, S.height, S.source_url, S.captured_at,
   CURRENT_TIMESTAMP(), @run_id);
