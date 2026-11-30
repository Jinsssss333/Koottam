export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}
export async function request(path, { method = "GET", body, signal } = {}) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      signal,
      cache: "no-store",
      headers:
        body instanceof FormData
          ? undefined
          : { "Content-Type": "application/json" },
      body:
        body instanceof FormData
          ? body
          : body === undefined
            ? undefined
            : JSON.stringify(body),
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError(
      "Connection lost. Check your network, then refresh the ledger before retrying a payment.",
      0,
    );
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    throw new ApiError(
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail
              .map((e) => `${e.loc?.slice(1).join(" ")}: ${e.msg}`)
              .join(". ")
          : "The backend could not complete this request.",
      response.status,
    );
  }
  return data;
}
export function parseEntry({ text, audio, draft }) {
  const body = new FormData();
  if (text) body.append("text", text);
  if (audio)
    body.append(
      "audio",
      audio,
      audio.type.includes("mp4")
        ? "recording.mp4"
        : audio.type.includes("ogg")
          ? "recording.ogg"
          : "recording.webm",
    );
  if (draft) body.append("active_draft_json", JSON.stringify(draft));
  return request("/voice/parse", { method: "POST", body });
}
export const money = (value) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(value ?? 0);
export const labels = {
  thrift_deposit: "Thrift deposit",
  internal_loan: "Internal loan",
  loan_repayment: "Loan repayment",
  attendance_fine: "Attendance fine",
  late_fine: "Late fine",
  trip_fund: "Trip fund",
};
export function draftReadback(draft) {
  return `${draft.member}, ${draft.items.map((i) => `${i.amount} rupees ${labels[i.type].toLowerCase()}${i.type === "internal_loan" ? `, ${i.tenure_months} months, monthly interest ${i.monthly_interest} rupees, installment ${i.monthly_installment} rupees` : ""}`).join(", ")}.${draft.remark ? ` Remark: ${draft.remark}.` : ""} Is that correct?`;
}
