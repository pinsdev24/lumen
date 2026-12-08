import { Client, cacheExchange, fetchExchange, subscriptionExchange } from "urql";
import { createClient as createWsClient } from "graphql-ws";

const httpUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/graphql";
const wsUrl = httpUrl.replace(/^http/, "ws");

export function makeClient(): Client {
  const exchanges = [cacheExchange, fetchExchange];
  if (typeof window !== "undefined") {
    const ws = createWsClient({ url: wsUrl });
    exchanges.push(
      subscriptionExchange({
        forwardSubscription(request) {
          const input = { ...request, query: request.query || "" };
          return {
            subscribe(sink) {
              const unsubscribe = ws.subscribe(input, sink);
              return { unsubscribe };
            },
          };
        },
      }),
    );
  }
  return new Client({ url: httpUrl, exchanges, requestPolicy: "cache-and-network" });
}
