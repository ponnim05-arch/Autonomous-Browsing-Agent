import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";

export interface PermissionRequest {
  id: string;
  question: string;
}

/** The agent waits here before anything that cannot simply be undone. Closing it means no. */
export function Permission({ request, onAnswer }: { request: PermissionRequest; onAnswer: (allowed: boolean) => void }) {
  const [question, ...exact] = request.question.split("\n");
  return (
    <Dialog title="The agent needs your permission" onClose={() => onAnswer(false)}>
      <p className="text-lg leading-relaxed break-words">{question}</p>
      {exact.length > 0 && (
        <pre className="mt-3 max-h-60 overflow-auto rounded-lg bg-raised px-3 py-2 text-sm break-words whitespace-pre-wrap">
          {exact.join("\n")}
        </pre>
      )}
      <div className="mt-6 flex justify-end gap-2">
        <Button variant="secondary" autoFocus onClick={() => onAnswer(false)}>
          Don't allow
        </Button>
        <Button onClick={() => onAnswer(true)}>Allow</Button>
      </div>
    </Dialog>
  );
}
