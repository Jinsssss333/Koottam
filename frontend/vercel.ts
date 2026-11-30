const backend = new URL(process.env.KOOTTAM_API_ORIGIN || "");
if (backend.protocol !== "https:" || backend.href !== backend.origin + "/") {
  throw new Error("Set KOOTTAM_API_ORIGIN to the HTTPS origin of the hosted Koottam API.");
}

export const config = {
  framework: "vite",
  rewrites: [
    { source: "/api/:path*", destination: backend.origin + "/api/:path*" },
    { source: "/meeting", destination: "/index.html" },
  ],
};
