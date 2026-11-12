// 시험용 서비스 부모 화면: 뷰어가 postMessage로 보낸 선택 영역을 모은다.
window.received = [];
window.addEventListener("message", (event) => window.received.push(event.data));
window.addEventListener("DOMContentLoaded", () => {
  document.getElementById("viewer").src = new URLSearchParams(location.search).get("src");
});
