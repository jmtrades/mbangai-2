import { api } from "./api";

export async function dashboard<T>(url: string): Promise<T> {
  let timer: number | undefined;
  try {
    return await Promise.race([api<T>(url), new Promise<never>((_,reject) => {
      timer = window.setTimeout(() => reject(new Error("Loading took too long. Please retry.")), 9000);
    })]);
  } finally { window.clearTimeout(timer); }
}
