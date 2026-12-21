# 클라우드 판정 화면

팀원이 설치 없이 링크만 열어 갈림·기사 쌍을 판정하는 정적 페이지다. 판정은 Supabase(Postgres)에 쌓이고, 담당자가 `pull-labels`로 내려받아 이 PC의 `data/galrim.db`에 합친다.

## 구조

```
팀원 브라우저 --(공개 키 + 팀 비밀번호)--> Supabase RPC 함수 --> 잠긴 테이블
담당자 PC     --(공개 키 + 관리자 비밀번호)--> push-review / pull-labels
```

- 테이블(`review_items`, `review_labels`, `review_config`)은 RLS를 켜고 정책을 두지 않아 공개 키로 직접 읽거나 쓸 수 없다.
- 읽기·쓰기는 `schema.sql`의 함수로만 하고, 모든 함수가 비밀번호를 확인한다. 검수자는 **자기 판정만** 볼 수 있다.
- 비밀 키(서비스 키)는 어디에도 쓰지 않는다. `config.js`에는 공개 키만 넣는다.
- 판정 대상에는 모델이 쓴 설명과 인용 문장만 실린다. 기사 쌍의 군집 층(어느 방법에서 뽑혔는지)과 코사인은 올리지 않는다.

## 설치 순서 (담당자, 한 번)

1. Supabase에서 새 프로젝트를 만든다(리전 Seoul 권장).
2. SQL Editor에서 `schema.sql` 전체를 실행한다.
3. 비밀번호를 정해 SQL Editor에서 실행한다. `setup-passcodes.sql`(gitignore됨)을 그대로 쓰거나 아래를 고쳐 쓴다.

   ```sql
   insert into public.review_config (role, passcode) values ('labeler', '팀비밀번호'), ('admin', '관리자비밀번호')
     on conflict (role) do update set passcode = excluded.passcode;
   ```

4. Project Settings → API Keys에서 Project URL과 publishable 키를 복사해 `config.js`와 galrim `.env`(`REVIEW_SUPABASE_URL`, `REVIEW_SUPABASE_KEY`)에 넣는다. `.env`의 `REVIEW_ADMIN_PASS`는 3번의 관리자 비밀번호와 같아야 한다.
5. 항목을 올린다.

   ```
   python -m galrim push-review 100
   ```

6. 이 폴더를 Vercel에 배포한다(정적 사이트, 빌드 없음).

   ```
   cd review-web
   npx vercel --prod
   ```

## 운영

- 진행 상황: `python -m galrim review-status`
- 판정 내려받기와 합치기: `python -m galrim pull-labels` (`--save 폴더`를 붙이면 검수자별 JSON도 저장한다)
- 항목을 바꿔 다시 올릴 때: `push-review 100 --prune` (목록에 없는 항목과 그 판정은 지운다)
- 판정이 끝나면 Supabase 프로젝트를 일시 중지하거나 Vercel 배포를 삭제한다.

## 주의

- 팀 비밀번호를 아는 사람은 누구나 아무 이름으로 들어와 그 이름의 판정을 볼 수 있다. 팀 안에서만 공유한다.
- `index.html`은 `noindex`로 검색에서 제외하지만 링크가 공개되므로, 끝나면 닫는다.
