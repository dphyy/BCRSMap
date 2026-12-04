CREATE TABLE `cache` (
	`key` text PRIMARY KEY NOT NULL,
	`value` text NOT NULL,
	`expires` integer NOT NULL
);
--> statement-breakpoint
CREATE TABLE `leases` (
	`key` text PRIMARY KEY NOT NULL,
	`owner` text NOT NULL,
	`expires` integer NOT NULL
);
--> statement-breakpoint
CREATE TABLE `provider_control` (
	`key` text PRIMARY KEY NOT NULL,
	`next_at` integer DEFAULT 0 NOT NULL,
	`cooldown` integer DEFAULT 0 NOT NULL,
	`day` text DEFAULT '' NOT NULL,
	`count` integer DEFAULT 0 NOT NULL,
	`slot0` real DEFAULT 0 NOT NULL,
	`slot1` real DEFAULT 0 NOT NULL
);
