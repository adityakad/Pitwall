import type { MetadataRoute } from "next";
import { SITE } from "@/lib/site";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      // no end to these: any word can be searched for, and every rule links to a question about it
      disallow: ["/regulations/search", "/*?ask="],
    },
    sitemap: `${SITE}/sitemap.xml`,
  };
}
