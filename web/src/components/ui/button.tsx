import { type ComponentProps } from 'react'
import { Slot } from 'radix-ui'
import { cva, type VariantProps } from 'class-variance-authority'
import { twMerge } from 'tailwind-merge'

const buttonVariants = cva(
  'btn inline-flex items-center justify-center whitespace-nowrap gap-2 font-semibold transition-colors focus-visible:outline-2 disabled:pointer-events-none disabled:opacity-50 [&_svg]:shrink-0',
  {
    variants: {
      variant: { default: 'primary', secondary: 'secondary', ghost: 'ghost' },
      size: { default: 'regular', sm: 'small', icon: 'icon-only' },
    },
    defaultVariants: { variant: 'default', size: 'default' },
  },
)
export function Button({
  className,
  variant,
  size,
  asChild,
  ...props
}: ComponentProps<'button'> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : 'button'
  return <Comp className={twMerge(buttonVariants({ variant, size }), className)} {...props} />
}
