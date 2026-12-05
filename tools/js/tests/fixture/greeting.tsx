export interface GreetingProps {
  name: string;
}

export function Greeting({ name }: GreetingProps) {
  return <h1 className="greeting">Hello, {name}</h1>;
}
