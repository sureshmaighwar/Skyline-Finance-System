import { motion } from "framer-motion";
import { AlertCircle, ArrowRight, Eye, EyeOff, Landmark, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { toast } from "sonner";
import { useNavigate } from "react-router-dom";
import api from "../api";
import { apiDataWithMessage } from "../envelope";
import { getApiErrorFromResponse, getApiErrorMessage } from "../lib/apiErrors";
import { csrfValidateStatus, loginValidateStatus } from "../lib/apiEnv";
import { Button, Card, Field, Input } from "../components/ui";

const loginSchema = z.object({
  identifier: z.string().min(3, "Enter your mobile number."),
  password: z.string().min(8, "Password must be at least 8 characters."),
});

type LoginFormValues = z.infer<typeof loginSchema>;

export default function LoginPage() {
  const nav = useNavigate();
  const [showPassword, setShowPassword] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    void api.get("/api/auth/csrf/", { validateStatus: csrfValidateStatus }).catch(() => undefined);
  }, []);
  const {
    register,
    handleSubmit,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: {
      identifier: "",
      password: "",
    },
  });

  const identifierValue = watch("identifier");
  const passwordValue = watch("password");

  useEffect(() => {
    setFormError(null);
  }, [identifierValue, passwordValue]);

  function showLoginError(message: string) {
    setFormError(message);
    toast.error(message, { id: "login-error", duration: 6000 });
  }

  async function onSubmit(values: LoginFormValues) {
    setFormError(null);
    try {
      const res = await api.post("/api/auth/login/", values, {
        validateStatus: loginValidateStatus,
      });

      if (res.status === 401) {
        showLoginError(
          getApiErrorFromResponse(res, "Incorrect mobile number or password. Please check and try again."),
        );
        return;
      }
      if (res.status === 429) {
        showLoginError(getApiErrorFromResponse(res, "Too many attempts. Please wait and try again."));
        return;
      }
      if (res.status !== 200) {
        showLoginError(getApiErrorFromResponse(res, "Sign in failed. Please try again."));
        return;
      }

      const { data, message } = apiDataWithMessage<{
        access?: string;
        refresh?: string;
        user: { role?: string };
      }>(res);
      if (!data?.user) {
        toast.error("Unexpected login response.");
        return;
      }
      try {
        localStorage.removeItem("skyline_access");
        localStorage.removeItem("skyline_refresh");
        localStorage.removeItem("skyline_user");
      } catch {
        /* ignore */
      }
      sessionStorage.setItem("skyline_user", JSON.stringify(data.user));
      toast.success(message || "Signed in successfully.");
      const role = (data.user?.role || "").toLowerCase();
      if (role === "receptionist") nav("/dashboard/receptionist");
      else if (role === "accounting_team") nav("/dashboard/accounting-team");
      else if (role === "accounting_head") nav("/dashboard/accounting-head");
      else if (role === "ceo") nav("/dashboard/ceo");
      else if (role === "admin") nav("/dashboard/admin/users");
      else nav("/");
    } catch (err: unknown) {
      showLoginError(getApiErrorMessage(err, "Sign in failed. Please try again."));
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_0.9fr]">
      <motion.section
        className="relative hidden overflow-hidden bg-slate-950 px-8 py-10 text-white lg:flex lg:flex-col lg:justify-between"
        initial={{ opacity: 0, x: -24 }}
        animate={{ opacity: 1, x: 0 }}
      >
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_top_left,rgba(129,140,248,0.32),transparent_34%),radial-gradient(circle_at_bottom_right,rgba(16,185,129,0.24),transparent_22%)]" />
        <div className="relative z-10">
          <div className="inline-flex items-center gap-3 rounded-full border border-white/10 bg-white/5 px-4 py-2 backdrop-blur">
            <div className="rounded-full bg-indigo-500/20 p-2 text-indigo-200">
              <Landmark className="h-5 w-5" />
            </div>
            <span className="text-sm font-medium tracking-wide text-slate-100">Sky-Line Tours Finance</span>
          </div>
          <div className="mt-10 max-w-xl">
            <p className="text-sm uppercase tracking-[0.32em] text-indigo-200">Enterprise Finance Workspace</p>
            <h1 className="mt-4 text-5xl font-semibold leading-tight">
              Secure dashboards for reception, accounting, and finance leadership.
            </h1>
            <p className="mt-5 text-lg leading-8 text-slate-300">
              Sign in to manage transactions, currencies, splits, and user access from one finance-grade control
              center.
            </p>
          </div>
        </div>

        <div className="relative z-10 grid gap-4 xl:grid-cols-2">
          {[
            {
              icon: ShieldCheck,
              title: "Role-aware access",
              body: "Every sign-in routes users to the dashboard intended for their finance responsibilities.",
            },
            {
              icon: ArrowRight,
              title: "Operational flow",
              body: "Move from reservation payment capture to settlement, reporting, and admin control without context switching.",
            },
          ].map((item) => (
            <div key={item.title} className="rounded-3xl border border-white/10 bg-white/5 p-5 backdrop-blur">
              <item.icon className="h-5 w-5 text-indigo-200" />
              <h2 className="mt-4 text-lg font-semibold">{item.title}</h2>
              <p className="mt-2 text-sm leading-6 text-slate-300">{item.body}</p>
            </div>
          ))}
        </div>
      </motion.section>

      <section className="flex min-h-screen items-center justify-center px-4 py-6 sm:px-6 sm:py-10">
        <motion.div
          className="w-full max-w-lg"
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.28 }}
        >
          <div className="mb-4 rounded-3xl border border-slate-200 bg-white/80 p-5 shadow-sm lg:hidden">
            <div className="inline-flex items-center gap-3 rounded-full border border-indigo-200 bg-indigo-50 px-4 py-2 text-indigo-700">
              <Landmark className="h-4 w-4" />
              <span className="text-sm font-medium">Sky-Line Tours Finance</span>
            </div>
            <h1 className="mt-4 text-2xl font-semibold text-slate-900 sm:text-3xl">Secure dashboards for finance operations</h1>
            <p className="mt-2 text-sm leading-6 text-slate-500">
              Sign in to access receptionist, accounting team, accounting head, or admin workspaces from one finance-grade control center.
            </p>
          </div>

          <Card className="overflow-hidden rounded-[28px] shadow-xl shadow-slate-200/70">
            <div className="bg-linear-to-r from-indigo-600 to-indigo-500 px-6 py-6 text-white sm:px-8">
              <p className="text-sm font-medium uppercase tracking-[0.32em] text-indigo-100">Welcome back</p>
              <h2 className="mt-3 text-2xl font-semibold sm:text-3xl">Sign in to Skyline Finance</h2>
              <p className="mt-2 text-sm text-indigo-100/90">
                Use your mobile number and assigned password to continue.
              </p>
            </div>

            <form className="space-y-5 px-6 py-6 sm:px-8 sm:py-8" onSubmit={handleSubmit(onSubmit)}>
              <Field label="Mobile number" error={errors.identifier?.message}>
                <Input type="tel" autoComplete="username" placeholder="+201001234567" {...register("identifier")} />
              </Field>

              <Field label="Password" error={errors.password?.message}>
                <div className="relative">
                  <Input
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    placeholder="Enter your password"
                    className="pr-12"
                    {...register("password")}
                  />
                  <button
                    type="button"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    aria-pressed={showPassword}
                    className="absolute inset-y-0 right-3 inline-flex items-center text-slate-400 transition hover:text-slate-700"
                    onClick={() => setShowPassword((prev) => !prev)}
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </Field>

              <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-500">
                Role-based access routes you automatically to receptionist, accounting team, accounting head, or admin
                workspace after successful login.
              </div>

              {formError ? (
                <div
                  role="alert"
                  className="flex items-start gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
                >
                  <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" aria-hidden />
                  <p>{formError}</p>
                </div>
              ) : null}

              <Button type="submit" className="w-full rounded-xl py-3 text-sm" loading={isSubmitting}>
                {isSubmitting ? "Signing in..." : "Sign in"}
              </Button>
            </form>
          </Card>
        </motion.div>
      </section>
    </div>
  );
}
