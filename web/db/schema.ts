import { sqliteTable, text, integer, real } from 'drizzle-orm/sqlite-core';

export const cache = sqliteTable('cache', {
  key: text('key').primaryKey(), value: text('value').notNull(), expires: integer('expires').notNull(),
});
export const providerControl = sqliteTable('provider_control', {
  key: text('key').primaryKey(), nextAt: integer('next_at').notNull().default(0),
  cooldown: integer('cooldown').notNull().default(0), day: text('day').notNull().default(''),
  count: integer('count').notNull().default(0), slot0: real('slot0').notNull().default(0), slot1: real('slot1').notNull().default(0),
});
export const leases = sqliteTable('leases', {
  key: text('key').primaryKey(), owner: text('owner').notNull(), expires: integer('expires').notNull(),
});
