import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "../../lib/classes";

const variants = cva("button", {
  variants: {
    variant: { primary: "button-primary", secondary: "button-secondary", quiet: "button-quiet" },
  },
  defaultVariants: { variant: "secondary" },
});

type ButtonProps = ComponentProps<"button"> & VariantProps<typeof variants> & { asChild?: boolean };

export function Button({ asChild, className, variant, type = "button", ...props }: ButtonProps) {
  const classes = cn(variants({ variant }), className);
  return asChild
    ? <Slot className={classes} {...props} />
    : <button className={classes} type={type} {...props} />;
}
