# Git 브랜치 운영 가이드

> 작성일: 2026-02-24
> 대상: attack-simulator 팀 전원 (김가경, 최동진, 김민석)

---

## 1. 브랜치 구조

```
main          ← 안정 릴리스 (직접 push 금지, PR only)
 └── develop  ← 개발 통합 (일상 작업 base)
      ├── feature/vm-executor      ← 기능 브랜치 예시
      ├── feature/dashboard
      └── fix/safety-guard-bug
```

| 브랜치 | 용도 | 직접 push | merge 방법 |
|--------|------|-----------|------------|
| `main` | 안정 릴리스 버전 | **X** | `develop` → `main` PR |
| `develop` | 개발 통합 | O | feature 브랜치 merge |
| `feature/*` | 기능 개발 | O (본인 것) | `develop`에 merge |
| `fix/*` | 버그 수정 | O (본인 것) | `develop`에 merge |

---

## 2. 초기 설정 (1회만)

기존 `master`를 사용하던 팀원은 아래 명령어를 실행:

```bash
git fetch --all --prune
git checkout -b main origin/main
git checkout -b develop origin/develop
git branch -d master
```

---

## 3. 일상 작업 흐름

### 3a. feature 브랜치로 작업하는 경우

```bash
# 1) develop 최신화
git checkout develop
git pull origin develop

# 2) feature 브랜치 생성
git checkout -b feature/기능이름

# 3) 작업 + 커밋
git add 파일명
git commit -m "feat: 설명"

# 4) develop에 merge
git checkout develop
git pull origin develop
git merge feature/기능이름
git push origin develop

# 5) feature 브랜치 정리
git branch -d feature/기능이름
```

### 3b. develop에서 직접 작업하는 경우 (소규모 변경)

```bash
git checkout develop
git pull origin develop
# ... 작업 ...
git add 파일명
git commit -m "fix: 설명"
git push origin develop
```

---

## 4. 릴리스 (안정화 완료 시)

```bash
# develop → main PR 생성
gh pr create --base main --head develop --title "v0.x 릴리스"

# 팀원 리뷰 후 merge (GitHub 웹에서 또는 CLI)
gh pr merge --merge
```

---

## 5. upstream 동기화

연구실 repo (`LABNGNS/lab_project`)도 `main`/`develop` 구조로 전환 완료.

```bash
# upstream 변경사항 가져오기
git fetch upstream
git checkout develop
git merge upstream/main
git push origin develop
```

---

## 6. 커밋 메시지 규칙

```
<type>: <설명>

type:
  feat:     새 기능
  fix:      버그 수정
  docs:     문서 변경
  test:     테스트 추가/수정
  refactor: 리팩토링 (기능 변경 없음)
  chore:    빌드, 설정 등 기타
```

예시:
```
feat: VM Executor SSH 기반 명령 실행 구현
fix: Playbook v3.1 rsyslogd 바이너리명 수정
docs: Core Service 통합 가이드 추가
test: Safety Guard 우회 테스트 30건 추가
```

---

## 7. 주의사항

- `main`에 직접 push하지 않는다 (반드시 PR)
- `develop`에 push하기 전에 `git pull`로 충돌 확인
- `.env`, 자격 증명 파일은 커밋하지 않는다
- Docker 이미지 변경 시 `docker-compose build --no-cache` 후 테스트
