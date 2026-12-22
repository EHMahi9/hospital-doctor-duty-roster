import { AuthIntro } from "./AuthIntro";
import { FormEvent, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { LockKeyhole, Mail } from "lucide-react";
import { toast } from "sonner";

import { authApi } from "@/api/endpoints";
import { errorMessage } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ServerStatusBanner } from "@/components/layout/ServerStatusBanner";
import { useAuthStore } from "@/store/authStore";

export function LoginPage() {
  const navigate = useNavigate();
  const { token, setSession } = useAuthStore();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  if (token) {
    return <Navigate to="/" replace />;
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    try {
      const response = await authApi.login(email, password);
      setSession(response.access_token, response.user);
      toast.success("Signed in successfully");
      navigate("/");
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex flex-col">
      <ServerStatusBanner />
      <main className="flex flex-1 items-center justify-center px-4 py-10">
        <div className="auth-wrap">
        <AuthIntro />
        <Card className="w-full">
            <CardHeader>
              <p className="auth-kicker">Secure Login</p><CardTitle>Welcome back</CardTitle><p className="text-sm text-muted-foreground">Sign in with your hospital account.</p>
            </CardHeader>
            <CardContent>
              <form className="space-y-4" onSubmit={onSubmit}>
                <div className="space-y-2">
                  <Label htmlFor="email">Email</Label>
                  <div className="relative">
                    <Mail className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
                    <Input
                      id="email"
                      name="login-email"
                      type="email"
                      autoComplete="username"
                      className="pl-9"
                      value={email}
                      onChange={(event) => setEmail(event.target.value)}
                    />
                  </div>
                </div>
                <div className="space-y-2">
                  <Label htmlFor="password">Password</Label>
                  <div className="relative">
                    <LockKeyhole className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
                    <Input
                      id="password"
                      name="login-password"
                      type="password"
                      autoComplete="current-password"
                      className="pl-9"
                      value={password}
                      onChange={(event) => setPassword(event.target.value)}
                    />
                  </div>
                </div>
                <Button className="w-full" disabled={loading}>
                  {loading ? "Signing in..." : "Sign in"}
                </Button>
              </form>
              <div className="mt-4 text-center text-sm text-muted-foreground">
                Looking for clinic hours?{" "}
                <Link className="font-semibold text-primary hover:text-primary/80" to="/clinic-schedule">
                  View the clinic schedule
                </Link>
              </div>
              <div className="mt-4 text-center text-sm text-muted-foreground">
                Have an invitation?{" "}
                <Link className="font-semibold text-primary hover:text-primary/80" to="/register">
                  Accept invitation
                </Link>
              </div>
            </CardContent>
          </Card>
        </div>
      </main>
    </div>
  );
}
