import { AuthIntro } from "./AuthIntro";
import { FormEvent, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { KeyRound, LockKeyhole, UserRoundPlus } from "lucide-react";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { authApi } from "@/api/endpoints";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuthStore } from "@/store/authStore";

export function RegisterPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { token: sessionToken, setSession } = useAuthStore();
  const [inviteToken, setInviteToken] = useState(searchParams.get("token") ?? "");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);

  if (sessionToken) {
    return <Navigate to="/" replace />;
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (password !== confirmPassword) {
      toast.error("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      const response = await authApi.acceptInvitation({
        token: inviteToken.trim(),
        password,
        full_name: fullName.trim() || undefined
      });
      setSession(response.access_token, response.user);
      toast.success("Invitation accepted. Welcome aboard.");
      navigate("/");
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="auth-wrap">
        <AuthIntro invite />
        <Card className="w-full">
          <CardHeader>
            <CardTitle>Accept Invitation</CardTitle>
          </CardHeader>
          <CardContent>
            <form className="space-y-4" autoComplete="off" onSubmit={onSubmit}>
              <div className="space-y-2">
                <Label htmlFor="invite-token">Invitation token</Label>
                <div className="relative">
                  <KeyRound className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
                  <Input
                    id="invite-token"
                    name="invite-token"
                    autoComplete="off"
                    className="pl-9"
                    value={inviteToken}
                    onChange={(event) => setInviteToken(event.target.value)}
                    required
                  />
                </div>
              </div>

              <div className="space-y-2">
                <Label htmlFor="full-name">Full name (optional for doctor invitations)</Label>
                <div className="relative">
                  <UserRoundPlus className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
                  <Input
                    id="full-name"
                    name="invite-full-name"
                    autoComplete="off"
                    className="pl-9"
                    value={fullName}
                    onChange={(event) => setFullName(event.target.value)}
                  />
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="invite-password">Password</Label>
                  <div className="relative">
                    <LockKeyhole className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
                    <Input
                      id="invite-password"
                      name="invite-password"
                      type="password"
                      autoComplete="new-password"
                      className="pl-9"
                      minLength={8}
                      value={password}
                      onChange={(event) => setPassword(event.target.value)}
                      required
                    />
                  </div>
                </div>
                <div className="space-y-2">
                  <Label htmlFor="invite-password-confirm">Confirm password</Label>
                  <div className="relative">
                    <LockKeyhole className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
                    <Input
                      id="invite-password-confirm"
                      name="invite-password-confirm"
                      type="password"
                      autoComplete="new-password"
                      className="pl-9"
                      minLength={8}
                      value={confirmPassword}
                      onChange={(event) => setConfirmPassword(event.target.value)}
                      required
                    />
                  </div>
                </div>
              </div>

              <Button className="w-full" disabled={loading}>
                {loading ? "Accepting..." : "Accept invitation"}
              </Button>
            </form>

            <div className="mt-4 text-center text-sm text-muted-foreground">
              Already have access?{" "}
              <Link className="font-semibold text-primary hover:text-primary/80" to="/login">
                Sign in
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
