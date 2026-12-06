export const DEFAULT_LEVEL = 0;

export function getHelloWorldString(level: number = DEFAULT_LEVEL): string {
  switch (level) {
    case 1:
      return "Hello, Star!";
    case 2:
      return "Hello, Superstar!";
    default:
      return "Hello, World!";
  }
}
