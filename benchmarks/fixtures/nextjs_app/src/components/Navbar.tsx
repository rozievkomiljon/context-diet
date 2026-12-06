export interface NavbarProps {
  title: string;
  userEmail?: string;
}

export function Navbar({ title, userEmail }: NavbarProps): string {
  return `${title} (${userEmail ?? 'guest'})`;
}
