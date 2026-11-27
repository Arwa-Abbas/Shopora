import { redirect } from "next/navigation";

/** Comparison happens inside the chat now ("compare the first and second"). */
export default function Page() {
  redirect("/chat");
}
