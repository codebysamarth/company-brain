import { AxiosError } from "axios";

export interface AppError {
  statusCode: number;
  message: string;
  description: string;
}

export function parseApiError(error: unknown): AppError {
  if (error && typeof error === "object" && "isAxiosError" in error) {
    const axiosError = error as AxiosError<{
      detail?: string | { msg?: string }[];
      error?: string;
      description?: string;
    }>;

    if (axiosError.response) {
      const data = axiosError.response.data as any;
      let msg = "An error occurred";
      if (typeof data?.detail === "string") {
        msg = data.detail;
      } else if (Array.isArray(data?.detail) && data.detail.length > 0) {
        const item = data.detail[0];
        if (typeof item === "string") {
          msg = item;
        } else if (item && typeof item === "object") {
          const loc = Array.isArray(item.loc)
            ? item.loc.filter((l: any) => l !== "body").join(".")
            : "";
          msg = loc ? `${loc}: ${item.msg || "Invalid value"}` : (item.msg || "Validation error");
        }
      } else if (data?.detail && typeof data.detail === "object" && "msg" in data.detail) {
        msg = String((data.detail as any).msg);
      } else if (typeof data?.error === "string") {
        msg = data.error;
      } else if (typeof data?.message === "string") {
        msg = data.message;
      } else if (data?.detail) {
        msg = JSON.stringify(data.detail);
      }

      return {
        statusCode: axiosError.response.status,
        message: msg,
        description: data?.description || axiosError.message,
      };
    }

    if (axiosError.request) {
      return {
        statusCode: 0,
        message: "Network Error",
        description: "Unable to reach the server. Please check your connection.",
      };
    }
  }

  if (error instanceof Error) {
    return {
      statusCode: 500,
      message: error.name || "Error",
      description: error.message,
    };
  }

  return {
    statusCode: 500,
    message: "Unknown Error",
    description: String(error),
  };
}
