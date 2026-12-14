import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold transition-colors",
  {
    variants: {
      variant: {
        default: "bg-blue-50 text-blue-700 border border-blue-200/70",
        teal: "bg-teal-50 text-teal-700 border border-teal-200/70",
        green: "bg-green-50 text-green-700 border border-green-200/70",
        amber: "bg-amber-50 text-amber-800 border border-amber-200/80",
        rose: "bg-rose-50 text-rose-700 border border-rose-200/80",
        purple: "bg-purple-50 text-purple-700 border border-purple-200/80",
        secondary: "bg-slate-100 text-slate-700 border border-slate-200/70",
        outline: "border border-slate-200 text-slate-700 bg-white",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return (
    <span className={cn(badgeVariants({ variant }), className)} {...props} />
  );
}

export { Badge, badgeVariants };
