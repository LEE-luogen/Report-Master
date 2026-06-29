export function toPrismaJson<T>(value: T): NonNullable<T> {
  if (value === null || value === undefined) {
    throw new Error("Prisma JSON field does not accept null or undefined");
  }
  return value as NonNullable<T>;
}

export function toPrismaJsonOptional<T>(
  value: T | null | undefined,
): NonNullable<T> | undefined {
  if (value === null || value === undefined) {
    return undefined;
  }
  return value as NonNullable<T>;
}
