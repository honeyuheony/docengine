// 뷰어 인수 시험이 띄울 chromium을 점수판과 같은 규칙(파이썬 docengine.bench.chromium)으로 고른다.
// 시험 모듈을 읽을 때가 아니라 브라우저를 띄우기 직전에 부른다. uv가 없어도 브라우저를 쓰지 않는 시험은 돌아야 한다.
import { execFileSync } from "node:child_process";

const REPO = new URL("../..", import.meta.url).pathname;
// 경로를 받지 못했을 때 돌려주는 없는 경로. 파이썬 규칙이 찾지 못했을 때처럼 launch가 이 경로로 실패한다.
export const NOT_FOUND = "chromium-not-found (DOCENGINE_CHROMIUM 없음, uv run python -m docengine.bench.chromium 실패";

export function chromiumExecutable(env = process.env) {
  // 빈 문자열은 파이썬 규칙처럼 주지 않은 것으로 본다.
  if (env.DOCENGINE_CHROMIUM) return env.DOCENGINE_CHROMIUM;
  try {
    const printed = execFileSync("uv", ["run", "--project", REPO, "python", "-m", "docengine.bench.chromium"], {
      encoding: "utf-8",
      env,
      stdio: ["ignore", "pipe", "pipe"],
    }).trim();
    return printed || `${NOT_FOUND}: 출력 없음)`;
  } catch (error) {
    // 오류를 올리지 않고 없는 경로로 돌려준다: launch가 이 경로와 원인을 담아 실패한다.
    return `${NOT_FOUND}: ${error.code ?? `종료 코드 ${error.status}`})`;
  }
}
