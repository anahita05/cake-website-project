import { useState } from "react";
import { Link, useSearchParams, useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { LuLock } from "react-icons/lu";
import AuthCard from "../components/login-register/AuthCard";
import InputField from "../components/login-register/InputField";
import { confirmPasswordReset } from "../service/auth.service";

const schema = z
  .object({
    password: z
      .string()
      .min(8, "Password must be at least 8 characters")
      .max(128, "Password is too long"),
    confirmPassword: z.string().min(1, "Please confirm your password"),
  })
  .refine((d) => d.password === d.confirmPassword, {
    message: "Passwords do not match",
    path: ["confirmPassword"],
  });

type FormValues = z.infer<typeof schema>;

export default function ResetPasswordPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const uid = params.get("uid") ?? "";
  const token = params.get("token") ?? "";
  const [serverError, setServerError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [done, setDone] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { password: "", confirmPassword: "" },
  });

  const onSubmit = async (data: FormValues) => {
    if (!uid || !token) {
      setServerError("Reset link is missing or invalid.");
      return;
    }
    setIsLoading(true);
    setServerError(null);
    try {
      await confirmPasswordReset({ uid, token, password: data.password });
      setDone(true);
      setTimeout(() => navigate("/login"), 1500);
    } catch (err) {
      setServerError(
        err instanceof Error ? err.message : "Could not reset password.",
      );
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <AuthCard
      title="Set a new password"
      subtitle="Choose a strong password for your account"
      panelProps={{
        icon: <LuLock className="w-7 h-7 text-white" />,
        title: (
          <>
            Choose a new
            <br />
            password
          </>
        ),
        subtitle: "Your new password must be at least 8 characters.",
        features: [
          "You'll be signed out everywhere",
          "Use a strong, unique password",
          "Back to sign in after reset",
        ],
      }}
    >
      {done ? (
        <div className="bg-green-50 border border-green-200 text-green-800 text-sm rounded-xl px-4 py-3">
          Password updated. Redirecting to sign in...
        </div>
      ) : (
        <form
          onSubmit={handleSubmit(onSubmit)}
          noValidate
          className="flex flex-col gap-3.5"
        >
          {(!uid || !token) && (
            <div className="bg-amber-50 border border-amber-200 text-amber-800 text-xs rounded-xl px-4 py-3">
              This reset link looks incomplete. Please use the link from your
              email.
            </div>
          )}
          {serverError && (
            <div
              role="alert"
              className="bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl px-4 py-3"
            >
              {serverError}
            </div>
          )}
          <InputField
            id="password"
            label="New password"
            type="password"
            showPasswordToggle
            placeholder="Min. 8 characters"
            autoComplete="new-password"
            error={errors.password?.message}
            {...register("password")}
          />
          <InputField
            id="confirmPassword"
            label="Confirm password"
            type="password"
            showPasswordToggle
            placeholder="Repeat your password"
            autoComplete="new-password"
            error={errors.confirmPassword?.message}
            {...register("confirmPassword")}
          />
          <button
            type="submit"
            disabled={isLoading}
            className="w-full h-10 rounded-xl text-sm font-semibold text-white bg-red-700 hover:bg-red-800 transition-all disabled:opacity-60 disabled:cursor-not-allowed flex items-center justify-center gap-2"
          >
            {isLoading ? (
              <>
                <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                Updating...
              </>
            ) : (
              "Reset password"
            )}
          </button>
          <p className="text-center text-xs text-neutral-400">
            <Link
              to="/login"
              className="text-red-700 font-semibold hover:text-red-900"
            >
              Back to sign in
            </Link>
          </p>
        </form>
      )}
    </AuthCard>
  );
}
