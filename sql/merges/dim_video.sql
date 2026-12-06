-- Refined dim_video from this run's staging rows. Re-running is safe (MERGE on video_id).
MERGE `{{dataset}}.dim_video` T
USING (
  SELECT
    video_id,
    JSON_VALUE(raw_json, '$.snippet.title') AS title,
    JSON_VALUE(raw_json, '$.snippet.description') AS description,
    SAFE_CAST(JSON_VALUE(raw_json, '$.snippet.publishedAt') AS TIMESTAMP) AS published_at,
    -- ISO 8601 duration such as P1DT2H3M4S or PT15M51S; missing parts count as 0.
    IF(JSON_VALUE(raw_json, '$.contentDetails.duration') IS NULL, NULL,
       IFNULL(SAFE_CAST(REGEXP_EXTRACT(JSON_VALUE(raw_json, '$.contentDetails.duration'), r'(\d+)D') AS INT64), 0) * 86400
     + IFNULL(SAFE_CAST(REGEXP_EXTRACT(JSON_VALUE(raw_json, '$.contentDetails.duration'), r'(\d+)H') AS INT64), 0) * 3600
     + IFNULL(SAFE_CAST(REGEXP_EXTRACT(JSON_VALUE(raw_json, '$.contentDetails.duration'), r'(\d+)M') AS INT64), 0) * 60
     + IFNULL(SAFE_CAST(REGEXP_EXTRACT(JSON_VALUE(raw_json, '$.contentDetails.duration'), r'(\d+)S') AS INT64), 0)) AS duration_s,
    IFNULL(JSON_VALUE_ARRAY(raw_json, '$.snippet.tags'), []) AS tags,
    JSON_VALUE(raw_json, '$.snippet.categoryId') AS category_id,
    JSON_VALUE(raw_json, '$.status.privacyStatus') AS privacy_status,
    COALESCE(JSON_VALUE(raw_json, '$.snippet.thumbnails.maxres.url'),
             JSON_VALUE(raw_json, '$.snippet.thumbnails.standard.url'),
             JSON_VALUE(raw_json, '$.snippet.thumbnails.high.url'),
             JSON_VALUE(raw_json, '$.snippet.thumbnails.medium.url'),
             JSON_VALUE(raw_json, '$.snippet.thumbnails.default.url')) AS current_thumbnail_url,
    ingested_at,
    run_id AS source_run_id
  FROM `{{dataset}}.stg_youtube_videos`
  WHERE run_id = @run_id
) S
ON T.video_id = S.video_id
WHEN MATCHED THEN UPDATE SET
  title = S.title, description = S.description, published_at = S.published_at,
  duration_s = S.duration_s, tags = S.tags, category_id = S.category_id,
  privacy_status = S.privacy_status, current_thumbnail_url = S.current_thumbnail_url,
  ingested_at = S.ingested_at, source_run_id = S.source_run_id
WHEN NOT MATCHED THEN INSERT
  (video_id, title, description, published_at, duration_s, tags, category_id,
   privacy_status, current_thumbnail_url, ingested_at, source_run_id)
VALUES
  (S.video_id, S.title, S.description, S.published_at, S.duration_s, S.tags, S.category_id,
   S.privacy_status, S.current_thumbnail_url, S.ingested_at, S.source_run_id);
