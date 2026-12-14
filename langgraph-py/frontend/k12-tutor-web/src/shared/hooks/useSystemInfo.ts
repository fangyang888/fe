import { useQuery } from "@tanstack/react-query";
import { fetchSystemInfo } from "@/shared/api/system";
import { useProfileStore } from "@/shared/stores/useProfileStore";

export function useSystemInfo() {
  const studentId = useProfileStore((s) => s.studentId);
  return useQuery({
    queryKey: ["system-info", studentId],
    queryFn: () => fetchSystemInfo(studentId),
    staleTime: 30_000,
  });
}
