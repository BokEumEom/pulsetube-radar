# AWS 없이 운영하는 PulseTube Radar

현재 화면은 원본 프로젝트의 Trend Radar 흐름을 독립적으로 재구현했습니다. Cloudflare Worker의 `/api/youtube/trending`이 YouTube Data API v3에서 대한민국·일본·미국 중 선택한 국가의 인기 영상 25개를 서버 측으로 조회하며 15분 엣지 캐시를 적용합니다. 운영 화면에는 샘플 데이터를 섞지 않으며, D1이 연결되면 예약 수집과 시계열 분석이 함께 활성화됩니다.

현재 구현된 범위:

- `YT_API_KEY` Worker Runtime Secret
- `videos.list(chart=mostPopular, regionCode=KR|JP|US)` 서버 측 호출과 국가 전환
- 3개국 전체 및 고정 8개 분야의 `videoCategoryId`별 조회와 국가·카테고리별 캐시
- 60초 클라이언트 자동 확인
- 현재 순위·누적 조회수·좋아요·게시 이후 평균 조회 속도
- 현재 스냅샷의 카테고리 점유율
- D1 2시간 스냅샷과 Cron Trigger (Free tier 안정화 모드)
- 직전 순위 대비 delta, 신규 진입·이탈, 실제 시간당 조회 증가량
- 세 번째 스냅샷부터 조회 가속도, 모집단 백분위, 모멘텀 점수, 급상승 판정
- 영상 길이 수집, 180초 이하 Shorts 후보 분류, Shorts·롱폼별 백분위와 Early Signals 화면
- 예약 수집 실행 상태, 성공 범위, 수집 영상 수, 예상 YouTube API 사용량
- 24시간·7일·30일 영상 시계열과 7일 카테고리 변화
- 30일 이력 보관 및 한정된 배치 정리

## 권장안: Cloudflare Workers + D1

Cloudflare 한 플랫폼 안에서 HTTP API, 정적 프런트엔드, 예약 수집, SQL 저장소를 운영합니다.

| 원본 AWS 구성 | Cloudflare 대체 |
| --- | --- |
| CloudFront + ALB | Workers Custom Domain / Worker Assets |
| ECS Fargate + FastAPI | TypeScript Worker (`fetch` handler) |
| APScheduler | Cron Trigger (`scheduled` handler) |
| DynamoDB | D1 |
| Secrets Manager | Worker Secrets |
| CloudWatch | Workers Logs + Analytics Engine |

구성:

```text
Browser → Cloudflare Worker → D1
                         ↘ YouTube Data API v3
Cron Trigger → Collector → D1
```

구현 디렉터리:

```text
worker/
  index.ts             # fetch + scheduled handlers
  youtube-store.ts     # D1 저장·조회·집계
db/
  schema.ts            # Drizzle schema
drizzle/
  0000_*.sql           # D1 migration
```

필수 설정:

- `YT_API_KEY`: Worker Secret
- `YT_API_KEY`는 Build Variable이 아닌 Runtime Secret으로 설정
- 생성되는 Wrangler 설정은 `keep_vars: true`로 대시보드 런타임 값을 보존하고, `secrets.required`로 키 누락 배포를 차단
- D1 binding: `DB`
- Cron: `0 */2 * * *` (UTC, 12회/일)
- 동일 15분 구간 중복 수집을 막는 `UNIQUE(region, scope, captured_bucket)` 제약
- 현재 API 응답 `Cache-Control: public, max-age=300, s-maxage=900, stale-while-revalidate=3600`
- 예약 수집 범위: 3개국 × (전체 + 8개 카테고리) = 2시간마다 27회 요청
- 예상 수집량: 회당 27 quota units, 하루 약 324 units(12회 예약 실행 기준, 직접 조회는 별도)

## Cloudflare Git 배포에서 D1 활성화

현재 Git 연동 배포는 D1 없이도 성공하도록 구성되어 있습니다. 시계열을 켜려면 아래 작업을 한 번 수행합니다.

1. Cloudflare Dashboard의 **Storage & Databases → D1 SQL database**에서 `pulsetube-radar-history`를 생성합니다.
2. 생성한 DB의 Console에서 마이그레이션을 번호 순서대로 실행합니다. 기존 DB는 아직 적용하지 않은 번호만 추가로 실행합니다. CLI를 사용한다면 다음과 같습니다.

   ```bash
   npx wrangler d1 execute pulsetube-radar-history --remote --file=drizzle/0000_sweet_invaders.sql
   npx wrangler d1 execute pulsetube-radar-history --remote --file=drizzle/0001_rich_overlord.sql
   npx wrangler d1 execute pulsetube-radar-history --remote --file=drizzle/0002_hesitant_songbird.sql
   ```

3. Workers Builds의 **Build variables and secrets**에 아래 빌드 변수를 추가합니다.

   | 이름 | 값 | 구분 |
   | --- | --- | --- |
   | `D1_DATABASE_ID` | 생성한 D1의 UUID | Build variable |
   | `D1_DATABASE_NAME` | `pulsetube-radar-history` | Build variable, 선택 |

4. 기존 `YT_API_KEY`는 **Runtime variables and secrets**의 Secret으로 유지합니다. 빌드 변수로 옮기지 않습니다.
5. 다시 배포하면 생성 Wrangler 설정에 `DB` binding과 2시간 Cron Trigger가 포함됩니다.

각 국가의 첫 수집 직후에는 비교 기준점 하나만 있으므로 순위 변화가 `–`로 보입니다. 다음 예약 수집(2시간)부터 변화량·신규 진입·진입/이탈 차트가 채워지고, 세 번째 수집부터 가속도와 급상승 판정이 활성화됩니다.

분석 API:

- `GET /api/youtube/history?region=KR&videoId=...&hours=168`
- `GET /api/youtube/category-trends?region=JP&hours=168`
- `GET /api/youtube/churn?region=US&hours=168`
- `GET /api/youtube/storage-status?region=KR`
- `GET /api/youtube/collector-status`

## Google AdSense 적용

광고는 홈의 채널 탐색과 인기 영상 목록 사이에 수동 인피드 슬롯 한 개만 표시합니다. 모바일에서는 최대 8개의 채널 카드를 지난 뒤 같은 슬롯이 표시됩니다. 히어로, Early Signals, Rising Keywords 상단에는 광고를 삽입하지 않습니다.

Cloudflare Dashboard의 **Workers & Pages → pulsetube-radar → Settings → Variables and Secrets**에서 다음 Runtime variables를 설정합니다. 게시자 ID와 슬롯 ID는 비밀값이 아니므로 일반 Text 변수로 등록합니다.

| 이름 | 예시 | 필수 |
| --- | --- | --- |
| `ADSENSE_PUBLISHER_ID` | `ca-pub-1234567890123456` | 예 |
| `ADSENSE_FEED_SLOT_ID` | `1234567890` | 광고 노출 시 |
| `ADSENSE_FEED_LAYOUT_KEY` | AdSense 인피드 광고 코드의 `data-ad-layout-key` 값 | 인피드 형식 사용 시 |

동작 방식:

- 게시자 ID가 유효하면 모든 HTML의 `<head>`에 AdSense 확인 메타 태그와 공식 스크립트를 주입합니다.
- 슬롯 ID가 함께 설정된 경우에만 홈의 광고 영역을 렌더링합니다. 설정 전에는 빈 광고 박스를 노출하지 않습니다.
- `https://서비스도메인/ads.txt`에는 게시자 ID를 이용한 Google DIRECT 항목을 자동으로 제공합니다.
- AdSense의 **광고 → 사이트 기준 → 자동 광고**는 끄고, 이 저장소의 수동 인피드 슬롯만 사용하는 것을 권장합니다. 자동 광고를 켜면 히어로나 Early Signals에도 임의로 광고가 배치될 수 있습니다.

심사 전 확인:

1. `/privacy`, `/terms`, `/contact`가 정상적으로 열리는지 확인합니다.
2. AdSense에서 사이트를 추가하고 게시자 ID를 Runtime variable에 등록한 뒤 재배포합니다.
3. `/ads.txt`가 HTTP 200과 올바른 게시자 ID를 반환하는지 확인합니다.
4. AdSense의 **개인정보 보호 및 메시지**에서 Google CMP를 활성화하고 EEA·영국·스위스 사용자의 동의 선택을 설정합니다.
5. 승인 후 인피드 광고 단위를 만든 뒤 슬롯 ID와 필요한 경우 레이아웃 키를 등록합니다.

## 대안: Vercel + Postgres

프런트엔드 팀이 Next.js App Router를 선호하거나 관계형 분석 쿼리를 빠르게 확장해야 할 때 적합합니다.

| 역할 | Vercel 구성 |
| --- | --- |
| 웹/SSR/API | Next.js + Vercel Functions |
| 예약 수집 | Vercel Cron → `/api/collect` |
| 저장소 | Neon/Supabase 등 Marketplace Postgres |
| 캐시/락 | Upstash Redis 또는 DB advisory lock |

`CRON_SECRET`으로 수집 엔드포인트를 보호하고, 데이터베이스의 unique key로 재시도 시 중복 적재를 막습니다.

## 적용된 데이터 모델

```sql
youtube_snapshots
  id, region, scope, category_id, captured_at, captured_bucket, item_count

youtube_rankings
  snapshot_id, video_id, rank, previous_rank, delta, is_new,
  views, likes, views_per_hour, previous_views_per_hour,
  view_acceleration, sample_count, velocity_percentile,
  acceleration_percentile, momentum_score, breakout_status,
  duration_seconds, video_format, format_population_size,
  title, channel, category_id, category_name, thumbnail,
  description, tags_json, published_at

youtube_collector_runs
  id, trigger, status, started_at, completed_at, scopes_total,
  scopes_succeeded, videos_collected, quota_units, error_summary
```

## 시간별 수집 순서

1. 대한민국(`KR`)·일본(`JP`)·미국(`US`)을 순회합니다.
2. 국가마다 `videos.list(chart=mostPopular, maxResults=25)` 전체 범위와 고정 8개 카테고리를 호출합니다.
3. 동일 국가의 직전 스냅샷과 비교해 순위 delta, 신규 진입, 시간당 조회수와 가속도를 계산합니다.
4. 영상 길이로 Shorts 후보(180초 이하)와 롱폼을 구분한 뒤, 같은 포맷 모집단의 속도·가속도 백분위로 급상승 신호를 판정합니다.
5. 국가·범위별 snapshot + ranking을 한 트랜잭션으로 저장하고 수집 실행 상태를 기록합니다.
6. `/api/youtube/trending`은 요청 국가의 최근 D1 스냅샷을 우선 사용하고 국가별 엣지 캐시를 적용합니다.
7. 30일을 넘긴 스냅샷과 실행 로그만 제한된 배치로 정리합니다. 직접 YouTube 조회는 저장하지 않습니다.

## 선택 기준

- **Cloudflare 권장:** 저비용, 한 플랫폼, 시간별 수집, 엣지 API, D1 정도면 충분한 현재 범위
- **Vercel 권장:** Next.js 중심 팀, Postgres 분석 확장, 인증·대시보드가 빠르게 커질 예정
- 데이터 규모가 커지면 수집기는 Cloudflare Worker에 두고, 분석 저장소만 외부 Postgres로 분리할 수도 있습니다.

## D1 Free tier 장애 복구 및 압축 저장 전환

2026-12-24 기준 두 제한은 독립적이다: 계정 쓰기 100,000행/일, DB당 500 MB. 2시간 간격의 전체 27개 범위는 324개 스냅샷/일, 최대 8,100개 순위행/일(기존 64,800). 인덱스 및 cascade 삭제, 로그와 다른 DB의 쓰기는 별도이며 실제 계정 쓰기량으로 확인한다. 직접 요청 fallback은 YouTube API를 사용하되 저장하지 않고 응답의 `historyEnabled=false`, `dataOrigin=youtube_api`로 구분한다. 신호용 이력은 가장 최근 9개 범위 완료 코호트를 135분 안에서 우선하며, 없는 경우 부분 코호트는 범위 수와 기준 시각을 표시한다.

### 1. 안전한 코드 배포 (기존 DB)

- `RADAR_STORAGE_LAYOUT`는 설정하지 않는다(기존 스키마). 2시간 Cron, 기존 30일 정책과 작은 정리 배치만 적용된다. 기존 저장 용량 오류는 코드만으로 즉시 해결된다고 가정하지 않는다.
- 기존 DB 및 계정의 `file_size`, `rows_written/read`를 확인한다. 예: `npx wrangler d1 info pulsetube-radar-history`, `npx wrangler d1 insights pulsetube-radar-history --sort-by=writes --sort-type=sum --limit=20 --json`. 파생 추정치는 측정값이 아니다.
- 새 코드 build/deploy 이후 생성 Wrangler 설정의 cron, DB binding, 기존 YT_API_KEY 유지 여부를 확인한다. 마지막 성공과 저장 시각, 다음 두 시간 경계 이후 27/27인지 확인한다.

### 2. 압축 저장 (별도의 신규 DB, 기본 비활성)

`db/compact-schema.sql`은 빈 DB 전용이다. 기존 운영 DB에 실행하지 않는다. `youtube_snapshot_payloads`에 순위 배열 한 행/범위·시각을 저장하고, 내용 해시로 버전별 영상 메타데이터를 재사용한다. 같은 날 동일 metadata는 DB에 다시 쓰지 않고 날짜 최초 관측만 갱신한다. `youtube_rankings` SQL 뷰는 기존 분석 조회의 열 이름을 유지한다. 과거 title/tags를 최신 값으로 덮지 않는다. 2시간 운영 중에도 30일 차트 기간은 보존하며, 압축 DB는 24시간 이후 시간 단위 마지막 실측 관측을 남긴다. 15분으로 복귀하는 것은 신규·갱신·삭제·인덱스와 read budget을 실제 측정한 뒤 별도 승인한다.

안전 절차:

1. Cloudflare의 DB 수/저장 한도에 여유가 있는지 확인. 구 DB는 그대로 보존. 트래픽이 적은 시간에 Cron 중단/재개 계획을 수립한다(원본 export 도중 DB 요청이 잠시 차단될 수 있다). `npx wrangler d1 export pulsetube-radar-history --remote --output=/secure/backup.sql`. 저장 위치와 접근권한을 확인하고 해시, 복원 검증을 수행한다. Time Travel bookmark만으로 독립 백업을 대체하지 않는다. YouTube 데이터 보관 정책에 맞춰 백업에도 만료 정책을 적용한다.
2. 로컬의 새 SQLite DB에 SQL export를 복원한다. 예: `sqlite3 /secure/legacy.sqlite < /secure/backup.sql`. `PRAGMA integrity_check`가 `ok`인지 확인하고 27개 범위와 시계열 기준점을 대조한다.
3. `python3 scripts/compact-history.py /secure/legacy.sqlite /secure/compact.sqlite`. 원본은 read-only. 변환기는 선택된 각각의 관측치에 대해 뷰에서 조회한 값이 원본과 일치하는지 검증하고 row count, metadata version 수, 파일 크기를 출력한다. 24h 이내 모든 실측 스냅샷, 그 이전 30일까지 scope/hour 마지막 샘플을 유지하고, 빈 구간을 조작하지 않는다. 결과 350MB 이하인지 확인. 24h, 7d, 30d API 응답과 9개의 scope 보존을 대조한다.
4. **새 DB**로만 가져온다. SQLite `.dump` SQL의 D1 import 호환성을 로컬 D1에서 검증하고, import 명령은 production ID와 전혀 다른 ID임을 확인한 뒤 실행한다. 기존 운영 DB를 대상으로 실행하지 않는다. D1 신규 DB 생성/가져오기는 계정 quota와 시간 여유가 확인된 경우에만 진행한다.
5. 별도 preview Worker에서 신규 DB와 `RADAR_STORAGE_LAYOUT=packed-v1` 런타임 변수로 전체 API 및 27개 scope의 수집을 확인한다. `EXPLAIN QUERY PLAN`, 실제 D1 `meta.rows_read`, `rows_written`과 query insights를 확인한다. SQL 뷰는 JSON 전개 비용이 있어 legacy 인덱스와 동일한 성능을 가정하지 않는다. 30일 history, 30일 signal baseline, 7일 validation, keyword, churn 모두 실제 샘플로 검사한다. DB <350MB, 계정 writes <70,000/day 및 reads <3,500,000/day를 목표로 삼고 충분한 여유 없으면 전환을 보류한다.
6. 사용자 확인 후에만 production DB binding과 레이아웃 변수를 함께 전환하고 실제 2~3회 연속 27/27 및 30일 차트 확인. 즉시 롤백할 수 있도록 기존 binding 값, legacy Worker 버전을 보존한다. 기존 legacy DB 삭제는 별도 결정과 백업 검증 없이 하지 않는다.

관리자 계정 접근이 없는 상태에서는 1단계 코드 변경과 2단계 로컬 검증까지만 가능하며, 실제 DB 용량 회복/운영 마이그레이션이 끝났다고 표시하지 않는다.

로컬 검증: 1일 synthetic 2,592개 스냅샷 × 25개 순위(64,800행), 675개 반복 메타데이터를 동일 관측 값으로 변환한 SQLite 결과는 46,301,184 bytes → 11,595,776 bytes (약 75.0% 감소). 이는 합성 데이터 결과이며 운영 DB의 저장 용량이나 과금 절감 수치로 사용하면 안 된다. 메타데이터 다양성/길이, 보관 및 실측 읽기량에 따라 결과가 달라진다. `npm test` 및 `python3 tests/test_compact_migration.py`로 재검증할 수 있다.

## Opportunity Radar (raw discovery live; derived analysis disabled by default)

- `/opportunities` is real YouTube Data API source browsing only; fictional data and the preview toggle have been removed (old demo query parameters are ignored). Four routes expose foreign popular charts, recent published popular videos, public subscriber filtering up to 50,000, and category/duration filters. Source order, returned statistics, and query timestamps are retained. GET `/api/youtube/discovery` has canonical 3-region/9-category chart keys and 3 small-channel keys, at most one videos.list and one channels.list per relevant cache miss; charts and small-mode base data share a cache. It directly uses public API data without reading/writing D1. Cache is location-local with 1h TTL; monitor quota usage and do not claim a global upper bound. Keep this page ad-free.
- `GET /api/youtube/opportunities` refuses access unless `RADAR_OPPORTUNITY_ANALYTICS_APPROVED=1`. Set this variable only after confirming the YouTube analytics/derived-metrics amendment has been accepted for this API project and use case: https://developers.google.com/youtube/terms/derived-metrics-policy . Review the advertising rule in section III.G.1.d independently; an analytics approval does not authorize ads.
- The endpoint reads no more than two complete 27-scope cohorts within a bounded recent window and verifies returned scope item counts. Declines stale data; previous/current gap must equal configured cadence. Foreign-only means absence from the **sample**, not lack of a country's viewers; observed gap is a capture-interval difference for an identical video, never an actual prediction or inferred topic match. Views are global video statistics. 3-minute duration bands are not official Shorts classification.
- The small-channel view checks up to 24 unique measured-growth candidate IDs across markets, then uses one batched `videos.list` and one batched `channels.list` lookup per cache miss. Hidden or missing public subscriber counts are not inferred. Cache keys ignore arbitrary query parameters; successful results cache for up to five minutes without exceeding the freshness threshold. Cloudflare Cache API is per location, so this does **not** guarantee an account-wide request ceiling.
- Enable first against a staging DB only after the free-tier recovery and verify measured D1 rows read per query (legacy **and** packed), concurrent cache misses across regions, YouTube quota, public subscriber data and full 27/27 cohorts. Both API calls and D1 reads must fit actual remaining free-tier budgets; no new D1 writes, storage migration, or Cron changes are introduced by this feature. Stop/rollback by removing the runtime flag and restoring the previous version if needed.
- Publish only after staging passes, 15-minute cadence is safely restored or the UI explicitly reflects the current emergency cadence, and owner approval for live analytics is verified. Keep the production flag unset until then. Existing home advertising configuration is untouched; separately verify policy compliance before enabling it.
