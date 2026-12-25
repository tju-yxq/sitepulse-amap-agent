-- 「商址智策 · SitePulse」 MySQL 8.0 / TDSQL-C Schema
-- Database: amap_site_agent (utf8mb4)

CREATE DATABASE IF NOT EXISTS `amap_site_agent`
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;

USE `amap_site_agent`;

CREATE TABLE IF NOT EXISTS `analysis_runs` (
  `id` VARCHAR(64) NOT NULL COMMENT 'UUID run identifier',
  `city` VARCHAR(64) NOT NULL COMMENT 'Target city name',
  `brand` VARCHAR(100) NOT NULL COMMENT 'Target chain brand',
  `category` VARCHAR(64) NOT NULL COMMENT 'Store category',
  `request_json` LONGTEXT NOT NULL COMMENT 'Original AnalyzeRequest JSON payload',
  `result_json` LONGTEXT NOT NULL COMMENT 'Full AnalysisRunResponse JSON payload',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT 'Creation timestamp (UTC)',
  PRIMARY KEY (`id`),
  KEY `idx_analysis_runs_created_at` (`created_at`),
  KEY `idx_analysis_runs_city_brand` (`city`, `brand`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Spatial site-selection analysis runs';

CREATE TABLE IF NOT EXISTS `amap_api_cache` (
  `cache_key` VARCHAR(128) NOT NULL COMMENT 'SHA-256/prefixed deterministic cache key',
  `api_name` VARCHAR(100) NOT NULL COMMENT 'Amap API / MCP tool name',
  `params_json` MEDIUMTEXT NOT NULL COMMENT 'Canonicalized request parameters JSON',
  `response_json` LONGTEXT NOT NULL COMMENT 'Cached Amap API response JSON',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT 'Cache write timestamp (UTC)',
  `expires_at` DATETIME NOT NULL COMMENT 'Cache expiration timestamp (UTC)',
  PRIMARY KEY (`cache_key`),
  KEY `idx_amap_cache_expires_at` (`expires_at`),
  KEY `idx_amap_cache_api_name` (`api_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Amap Web Service / MCP response cache';

CREATE TABLE IF NOT EXISTS `tool_call_logs` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT 'Auto-increment log ID',
  `run_id` VARCHAR(64) NOT NULL COMMENT 'Associated analysis_runs.id',
  `tool_name` VARCHAR(100) NOT NULL COMMENT 'MCP/REST tool identifier',
  `provider` VARCHAR(32) NOT NULL DEFAULT 'amap_mcp' COMMENT 'amap_mcp | amap_rest | amap_demo | llm',
  `params_json` MEDIUMTEXT NOT NULL COMMENT 'Sanitized tool parameters JSON',
  `status` VARCHAR(32) NOT NULL DEFAULT 'ok' COMMENT 'ok | error | fallback',
  `latency_ms` INT NOT NULL DEFAULT 0 COMMENT 'Call latency in milliseconds',
  `cached` TINYINT(1) NOT NULL DEFAULT 0 COMMENT '1 if served from cache, 0 otherwise',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT 'Log timestamp (UTC)',
  PRIMARY KEY (`id`),
  KEY `idx_tool_logs_run_id` (`run_id`),
  KEY `idx_tool_logs_created_at` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Per-run Amap MCP & LLM tool invocation trace';
