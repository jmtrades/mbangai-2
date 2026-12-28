const limit = 30 * 60 * 1000;
export function terminal(error: unknown) {
  return [401, 403, 404, 410].includes(Number((error as {status?:number})?.status));
}

// Carry the deadline across effect remounts without trusting server clocks.
export async function pollRender<T extends {status:string}>(job:T, read:()=>Promise<T>): Promise<T> {
  const started = (job as T & {pollStart?:number}).pollStart ?? Date.now();
  const failed = {...job, status:"failed", stage:"Expired", message:"This render is no longer available. Check your drafts before trying again."};
  if (Date.now()-started >= limit) return failed;
  try { return {...await read(), pollStart: started}; }
  catch (error) { return terminal(error) ? failed : {...job,pollStart:started}; }
}
